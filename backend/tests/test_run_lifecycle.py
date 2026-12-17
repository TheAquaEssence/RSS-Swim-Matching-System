import csv
import io
import json
import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import server
from backend.jackrabbit_bundle import CLASSES_FILE, STUDENTS_FILE
from backend.services.result_recovery import recover_result, remember_result
from backend.tests.test_jackrabbit_bundle import _csv_text, _post_bundle, _test_services, make_bundle
from backend.tests.test_jackrabbit_roster import pair_files
from backend.tests.test_partial_run import complete_profile


def ready_run(tmp_path, monkeypatch):
    monkeypatch.setattr(server, 'GENERATE_RATE_LIMIT_SECONDS', 0)
    files = pair_files()
    rows = list(csv.DictReader(io.StringIO(files[CLASSES_FILE])))
    for row in rows:
        row['instructor_id'] = '00301'
        row['Instructors'] = 'Synthetic Coach'
    files[CLASSES_FILE] = _csv_text(CLASSES_FILE, [list(r.values()) for r in rows])
    students = list(csv.DictReader(io.StringIO(files[STUDENTS_FILE])))
    for row in students:
        row['Special Needs'] = 'Use visual cues'
    files[STUDENTS_FILE] = _csv_text(STUDENTS_FILE, [list(r.values()) for r in students])
    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services))
    imported = _post_bundle(client, make_bundle(files=files))
    assert imported.status_code == 200, imported.text
    complete_profile(client, '00301')
    complete_profile(client, '00302')
    return services, client, files


@pytest.mark.parametrize('choice', ['keep', 'reassign'])
def test_assignment_choice_required_and_applied(tmp_path, monkeypatch, choice):
    services, client, _ = ready_run(tmp_path, monkeypatch)
    source = Path(services.state.settings['last_selected_files']['classes'])
    original = source.read_bytes()
    pending = client.post('/api/generate', json={})
    assert pending.status_code == 409, pending.text
    assert pending.json()['existing_assignments'][0]['instructors'][0][0] == '00301'
    assert not list((tmp_path / 'jobs').glob('*/classes_filled.csv'))
    result = client.post('/api/generate', json={'assignment_choice': choice})
    assert result.status_code == 200, result.text
    if choice == 'keep':
        assert result.json()['matches'][0]['instructor_id'] == '00301'
        assert 'pre_assigned_instructor' in result.json()['matches'][0]['flag_codes']
    else:
        assert 'pre_assigned_instructor' not in result.json()['matches'][0]['flag_codes']
    assert source.read_bytes() == original


def test_keep_cannot_override_second_member_qualification(tmp_path, monkeypatch):
    services, client, _ = ready_run(tmp_path, monkeypatch)
    path = Path(services.state.settings['last_selected_files']['swimmers'])
    reader = csv.DictReader(io.StringIO(path.read_text()))
    rows = list(reader)
    complete_profile(client, '00301', adapted=0)
    rows[0]['has_special_needs'] = '0'
    rows[0]['special_needs_details'] = ''
    rows[1]['has_special_needs'] = '1'
    with path.open('w', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=reader.fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    result = client.post('/api/generate', json={'assignment_choice': 'keep'})
    assert result.status_code == 400
    assert 'qualification' in result.json()['error']
    # Reject at Keep review, even if the isolated worker would also reject it.
    assert not list((tmp_path / 'jobs').glob('*/request.json'))
    assert not list((tmp_path / 'jobs').glob('*/classes_filled.csv'))


def test_old_database_history_does_not_influence_new_run(tmp_path, monkeypatch):
    services, client, files = ready_run(tmp_path, monkeypatch)
    services.repository.import_jackrabbit_pairings_csv(
        'swimmer_id,instructor_id,session\n00101,00302,Old\n00102,00302,Old\n')
    assert _post_bundle(client, make_bundle(files=files)).status_code == 200
    result = client.post('/api/generate', json={'assignment_choice': 'reassign', 'selected_session_ids': [1]})
    assert result.status_code == 200, result.text
    assert 'continuity' not in result.json()['matches'][0]['reason'].lower()
    selected_history = Path(services.state.last_job_dir) / 'historical_pairings_current.csv'
    assert list(csv.DictReader(io.StringIO(selected_history.read_text()))) == []
    assert services.repository.list_sessions_with_counts()
    # Supplying history explicitly still enables the established continuity path.
    current = tmp_path / 'current_history.csv'
    current.write_text('swimmer_id,instructor_id,session,num_sessions\n00101,00302,Now,4\n00102,00302,Now,3\n')
    services.state.settings['last_selected_files']['historical_pairings'] = str(current)
    result = client.post('/api/generate', json={'assignment_choice': 'reassign'})
    assert result.status_code == 200, result.text
    assert result.json()['matches'][0]['instructor_id'] == '00302'
    assert 'continuity' in result.json()['matches'][0]['reason'].lower()


def test_latest_result_recovers_without_becoming_history(tmp_path, monkeypatch):
    services, client, _ = ready_run(tmp_path, monkeypatch)
    result = client.post('/api/generate', json={'assignment_choice': 'reassign'})
    assert result.status_code == 200, result.text
    next_classes = tmp_path / 'next_classes.csv'
    next_classes.write_text('class_id\n00999\n', encoding='utf-8')
    services.state.settings['last_selected_files']['classes'] = str(next_classes)
    server.save_settings(services.state.settings, services.paths.settings_path)
    restarted = server.create_application_services(paths=services.paths)
    assert restarted.state.last_job_dir == services.state.last_job_dir
    reopened = TestClient(server.create_app(restarted))
    response = reopened.get('/api/latest_generation_result')
    assert response.status_code == 200
    assert response.json()['has_result'] is True
    assert response.json()['matches'] == result.json()['matches']
    download = reopened.get(response.json()['result_files']['filled_classes_export'])
    assert download.status_code == 200
    row, = csv.DictReader(io.StringIO(download.text))
    assert row['class_id'] == '00201'
    assert {row['swimmer_1_id'], row['swimmer_2_id']} == {'00101', '00102'}
    assert row['instructor_id'] == result.json()['matches'][0]['instructor_id']
    assert restarted.state.settings['last_selected_files']['classes'] == str(next_classes)
    assert restarted.repository.list_sessions_with_counts() == []
    (Path(restarted.state.last_job_dir) / 'classes_filled.csv').unlink()
    assert_unavailable_after_restart(tmp_path)


@pytest.fixture
def saved_job(tmp_path):
    job = tmp_path / 'jobs' / 'job_0123456789abcdef0123456789abcdef'
    job.mkdir(parents=True)
    (job / 'classes_filled.csv').write_text('class_id\n00201\n', encoding='utf-8')
    result = {
        'ok': True, 'matches': [], 'unassigned': [], 'summary': {},
        'result_files': {'classes_filled': 'classes_filled.csv'},
    }
    (job / 'result.json').write_text(json.dumps(result), encoding='utf-8')
    remember_result(job)
    assert recover_result(job.parent) == str(job)
    return job


def assert_unavailable_after_restart(tmp_path):
    restarted = _test_services(tmp_path)
    assert restarted.state.last_job_dir == ''
    response = TestClient(server.create_app(restarted)).get('/api/latest_generation_result')
    assert response.status_code == 200
    assert response.json() == {'ok': True, 'has_result': False}
    assert restarted.repository.list_sessions_with_counts() == []


@pytest.mark.parametrize('field,wrong_type', [
    ('ok', 1), ('matches', {}), ('unassigned', {}), ('result_files', []), ('summary', []),
])
@pytest.mark.parametrize('missing', [True, False], ids=['missing', 'mistyped'])
def test_restart_rejects_invalid_success_fields(tmp_path, saved_job, field, wrong_type, missing):
    path = saved_job / 'result.json'
    result = json.loads(path.read_text(encoding='utf-8'))
    if missing:
        del result[field]
    else:
        result[field] = wrong_type
    path.write_text(json.dumps(result), encoding='utf-8')
    assert_unavailable_after_restart(tmp_path)


@pytest.mark.parametrize('contents', [None, '{', '[]', '{"ok": false, "error": "Failed"}'])
def test_restart_rejects_missing_malformed_or_failed_result(tmp_path, saved_job, contents):
    path = saved_job / 'result.json'
    if contents is None:
        path.unlink()
    else:
        path.write_text(contents, encoding='utf-8')
    assert_unavailable_after_restart(tmp_path)


@pytest.mark.parametrize('value', [float('nan'), '\ud800'])
def test_restart_rejects_result_that_cannot_be_served_as_json(tmp_path, saved_job, value):
    path = saved_job / 'result.json'
    result = json.loads(path.read_text(encoding='utf-8'))
    result['summary']['value'] = value
    path.write_text(json.dumps(result), encoding='utf-8')
    assert_unavailable_after_restart(tmp_path)


@pytest.mark.parametrize('days', [0, 1])
def test_restart_skips_expired_job_before_cleanup(tmp_path, saved_job, monkeypatch, days):
    monkeypatch.setenv('AQUA_JOB_RETENTION_DAYS', str(days))
    if days:
        old = time.time() - 2 * 86400
        os.utime(saved_job, (old, old))
    assert_unavailable_after_restart(tmp_path)
    assert saved_job.is_dir()


def test_recovery_rejects_pointer_outside_jobs(tmp_path):
    (tmp_path / 'latest_result.json').write_text(json.dumps({'job_id': '../other'}))
    assert recover_result(tmp_path) == ''


def test_stale_assignment_choice_requires_new_review(tmp_path, monkeypatch):
    services, client, _ = ready_run(tmp_path, monkeypatch)
    pending = client.post('/api/generate', json={}).json()
    source = Path(services.state.settings['last_selected_files']['classes'])
    source.write_text(source.read_text().replace('00301', '00302'))
    result = client.post('/api/generate', json={
        'assignment_choice': 'keep', 'assignment_fingerprint': pending['assignment_fingerprint'],
    })
    assert result.status_code == 409
    assert not list((tmp_path / 'jobs').glob('*/classes_filled.csv'))


def test_legacy_multislot_input_is_blocked_before_matching(tmp_path, monkeypatch):
    services, client, _ = ready_run(tmp_path, monkeypatch)
    classes = tmp_path / 'legacy.csv'
    classes.write_text('class_id,instructor_id,day_of_week,start_time,end_time\n'
                       '01,,Monday,09:00,09:30\n02,,Monday,10:00,10:30\n')
    services.state.settings['last_selected_files']['classes'] = str(classes)
    result = client.post('/api/generate', json={'assignment_choice': 'reassign'})
    assert result.status_code == 400
    assert '09:00' in result.json()['error'] and '10:00' in result.json()['error']
    assert 'No matching' in result.json()['error']
    assert not list((tmp_path / 'jobs').glob('*/classes_filled.csv'))


def test_clear_history_does_not_restore_default(tmp_path, monkeypatch):
    services, client, _ = ready_run(tmp_path, monkeypatch)
    settings = services.state.settings
    fallback = tmp_path / 'default_history.csv'
    fallback.write_text('swimmer_id,instructor_id,session,num_sessions\n00101,00302,old,9\n')
    settings['default_files']['historical_pairings'] = str(fallback)
    assert client.post('/api/clear_file', json={'purpose': 'historical_pairings'}).status_code == 200
    assert client.get('/api/settings').json()['last_selected_files']['historical_pairings'] == ''
    result = client.post('/api/generate', json={'assignment_choice': 'reassign'})
    assert result.status_code == 200
    history = Path(services.state.last_job_dir) / 'historical_pairings_current.csv'
    assert '00302' not in history.read_text()
