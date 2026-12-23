import csv
import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import server
from data_generation.reconcile_fixed_roster import _pdf_cells
from backend.jackrabbit_bundle import CLASSES_FILE, STAFF_FILE, STUDENTS_FILE
from backend.tests.roster_support import (
    _csv_text, _post_bundle, _test_services, complete_profile, make_bundle, mixed_files,
)


def test_missing_level_keeps_pair_unassigned_but_matches_other_group(tmp_path):
    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services))
    assert _post_bundle(client, make_bundle(files=mixed_files('level'))).status_code == 200
    complete_profile(client, '00301')
    # The other supplied instructor stays available with an incomplete profile.
    response = client.post('/api/generate', json={'selected_session_ids': [], 'assignment_choice': 'reassign'})
    assert response.status_code == 200, response.text
    result = response.json()
    assert len(result['matches']) == 1
    assert result['matches'][0]['swimmer_id'] == '00103'
    assert {r['swimmer_id'] for r in result['unassigned']} == {'00101', '00102'}
    assert all('missing_required_information' in r['flag_codes'] for r in result['unassigned'])
    assert result['incomplete_instructors'][0]['instructor_id'] == '00302'
    job = Path(services.state.last_job_dir)
    with (job / 'classes_filled.csv').open(newline='', encoding='utf-8') as f:
        rows = {r['class_id']: r for r in csv.DictReader(f)}
    assert rows['00201']['instructor_id'] == ''
    assert rows['00201']['swimmer_1_id'] == '00101'
    assert rows['00201']['swimmer_2_id'] == '00102'
    assert rows['00201']['swimmer_1_name'] == 'Ada, Jr. Example'
    assert rows['00201']['swimmer_2_name'] == 'Second Synthetic Example'
    downloads = result['result_files']
    for key, filename in [('classes_filled', 'classes_filled.csv'), ('pdf', 'matching_report.pdf'), ('report', 'report.txt')]:
        download = client.get(downloads[key])
        assert download.status_code == 200
        assert download.content == (job / filename).read_bytes()
    report = (job / 'report.txt').read_text()
    assert 'Total Swimmers: 3' in report
    assert 'Assigned Swimmers: 1' in report
    assert 'Unassigned Swimmers: 2' in report
    assert rows['00201']['review_severity'] == 'review'
    assert 'Missing information' in rows['00201']['match_reason']
    profiles = json.loads((job / 'profiles.json').read_text(encoding='utf-8'))
    assert profiles['swimmers']['00101']['skill_level'] is None
    pdf = _pdf_cells(job / 'matching_report.pdf')
    assert 'Monday 16:00 to 16:30' in pdf
    assert pdf.count('Class ID') == 2
    assert pdf.count('00201') == 2
    assert pdf.count('00202') == 1


@pytest.mark.parametrize('missing', ['age', 'needs'])
def test_unknown_requirement_restricts_staff_without_holding_the_pair(tmp_path, missing):
    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services))
    assert _post_bundle(client, make_bundle(files=mixed_files(missing))).status_code == 200
    complete_profile(client, '00301', adapted=0)
    response = client.post('/api/generate', json={'selected_session_ids': [], 'assignment_choice': 'reassign'})
    result = response.json()
    # Nobody holds the needed qualification, so the pair stays visible and unassigned.
    assert {r['swimmer_id'] for r in result['unassigned']} >= {'00101', '00102'}
    assert not any('missing_required_information' in r['flag_codes'] for r in result['unassigned'])


def test_old_database_instructor_cannot_join_new_import_pool(tmp_path):
    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services))
    assert _post_bundle(client, make_bundle(files=mixed_files(None))).status_code == 200
    complete_profile(client, '00301')
    complete_profile(client, '00302')
    files = mixed_files(None)
    files[STAFF_FILE] = _csv_text(STAFF_FILE, [['00302', 'Synthetic Coach', 'Active', 'Instructor', '1']])
    classes = list(csv.reader(io.StringIO(files[CLASSES_FILE])))[1:]
    for row in classes:
        row[2] = row[3] = ''
    files[CLASSES_FILE] = _csv_text(CLASSES_FILE, classes)
    assert _post_bundle(client, make_bundle(files=files)).status_code == 200
    result = client.post('/api/generate', json={'selected_session_ids': [], 'assignment_choice': 'reassign'})
    assert result.status_code == 200, result.text
    assert result.json()['matches']
    assert {r['instructor_id'] for r in result.json()['matches']} == {'00302'}
    assert services.repository.get_instructor('00301') is not None
    with (Path(services.state.last_job_dir) / 'instructors_db.csv').open(newline='', encoding='utf-8') as f:
        assert [r['instructor_id'] for r in csv.DictReader(f)] == ['00302']


def test_unknown_permissions_leave_restricted_bookings_open_and_explained(tmp_path):
    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services))
    assert _post_bundle(client, make_bundle(files=mixed_files(None))).status_code == 200
    result = client.post('/api/generate', json={'selected_session_ids': [], 'assignment_choice': 'reassign'})
    assert result.status_code == 200, result.text
    payload = result.json()
    assert payload['matches'] == []
    assert len(payload['unassigned']) == 3
    assert len(payload['incomplete_instructors']) == 2
    assert all(g['reason_code'] == 'qualification_failure' for g in payload['unassigned_groups'])
    assert all(
        g['reason_details']['unverified_instructors'] == [
            {'instructor_id': iid, 'qualifications': ['adapted']} for iid in ('00301', '00302')
        ] and 'Permission unknown' in g['reason']
        for g in payload['unassigned_groups']
    )


def test_empty_instructor_pool_preserves_groups_for_review(tmp_path):
    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services))
    assert _post_bundle(client, make_bundle(files=mixed_files(None))).status_code == 200
    pool = tmp_path / "empty.csv"
    pool.write_text("instructor_id\n", encoding="utf-8")
    services.state.settings["last_selected_files"]["instructors"] = str(pool)
    response = client.post("/api/generate", json={"assignment_choice": "reassign"})
    assert response.status_code == 200
    groups = response.json()["unassigned_groups"]
    assert {g["class_id"]: g["ids"] for g in groups} == {"00201": ["00101", "00102"], "00202": ["00103"]}
    assert all("available_instructors" in g["missing_information"]["class"] for g in groups)
    assert all(g["reason_code"] == "missing_required_information" for g in groups)


@pytest.mark.parametrize("problem", ["missing-time", "duplicate-slot", "missing-id"])
def test_invalid_active_class_cannot_disappear_on_import(tmp_path, problem):
    files = mixed_files(None)
    rows = list(csv.reader(io.StringIO(files[CLASSES_FILE])))[1:]
    if problem == "missing-time":
        rows[-1][5] = ""
    elif problem == "missing-id":
        rows[-1][0] = ""
    else:
        duplicate = rows[0].copy()
        duplicate[5:7] = ["05:00 PM", "05:30 PM"]
        rows.append(duplicate)
    files[CLASSES_FILE] = _csv_text(CLASSES_FILE, rows)
    services = _test_services(tmp_path)
    response = _post_bundle(TestClient(server.create_app(services)), make_bundle(files=files))
    assert response.status_code == 400
    assert not services.state.settings["last_selected_files"]["classes"]
    assert not (tmp_path / "data" / "imports").exists()


def test_nameless_student_retains_pair_constraints(tmp_path):
    files = mixed_files(None)
    rows = list(csv.reader(io.StringIO(files[STUDENTS_FILE])))[1:]
    rows[1][1:3] = ["", ""]
    rows[1][6] = "16"
    files[STUDENTS_FILE] = _csv_text(STUDENTS_FILE, rows)
    client = TestClient(server.create_app(_test_services(tmp_path)))
    assert _post_bundle(client, make_bundle(files=files)).is_success
    report = client.get("/api/settings").json()["source_readiness"]
    assert report["can_generate"] and report["status"] == "partial"
    pair = next(g for g in report["incomplete_groups"] if g["class_id"] == "00201")
    assert "first_name" in pair["reason"] and pair["ids"] == ["00101", "00102"]
    response = client.post("/api/generate", json={"assignment_choice": "reassign"})
    assert response.is_success, response.text
    held = next(g for g in response.json()["unassigned_groups"] if g["class_id"] == "00201")
    assert held["ids"] == pair["ids"] and "first_name" in held["reason"]
