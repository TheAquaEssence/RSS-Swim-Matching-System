import csv
import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import server
from backend.jackrabbit_bundle import CLASSES_FILE, STUDENTS_FILE
from backend.services.result_recovery import recover_result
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
    restarted = _test_services(tmp_path)
    assert restarted.state.last_job_dir == services.state.last_job_dir
    response = TestClient(server.create_app(restarted)).get('/api/latest_generation_result')
    assert response.json()['has_result'] is True
    assert response.json()['matches'] == result.json()['matches']
    assert restarted.repository.list_sessions_with_counts() == []
    (Path(restarted.state.last_job_dir) / 'classes_filled.csv').unlink()
    assert recover_result(tmp_path / 'jobs') == ''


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
