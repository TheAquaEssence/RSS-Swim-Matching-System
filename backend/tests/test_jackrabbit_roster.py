import csv
import io

import pytest
from fastapi.testclient import TestClient

from backend import server
from backend.jackrabbit_bundle import CLASSES_FILE, PAIRINGS_FILE, STUDENTS_FILE
from backend.tests.test_jackrabbit_bundle import (
    _complete_files, _csv_text, _post_bundle, _selected_csv, _test_services, make_bundle,
)


def pair_files():
    files = _complete_files()
    rows = list(csv.reader(io.StringIO(files[STUDENTS_FILE])))[1:]
    second = list(rows[0])
    second[0] = "00102"
    second[1] = "Second Synthetic"
    files[STUDENTS_FILE] = _csv_text(STUDENTS_FILE, [*rows, second])
    files[PAIRINGS_FILE] = _csv_text(PAIRINGS_FILE, [
        ["00101", "00201", "", "Synthetic group", "", "active"],
        ["00102", "00201", "", "Synthetic group", "", "active"],
        ["00101", "00201", "00301", "Synthetic group", "", "active"],
    ])
    return files


def test_pair_enrollment_without_instructor_or_session_imports_as_fixed_roster(tmp_path):
    services = _test_services(tmp_path)
    result = _post_bundle(TestClient(server.create_app(services)), make_bundle(files=pair_files()))
    assert result.status_code == 200, result.text
    assert result.json()["pairings_imported"] == 0
    assert result.json()["pairings_skipped"] == 0
    classes = _selected_csv(services, "classes")
    assert len(classes) == 1
    assert classes[0]["swimmer_1_id"] == "00101"
    assert classes[0]["swimmer_2_id"] == "00102"
    assert classes[0]["instructor_id"] == ""
    assert classes[0]["instructor_name"] == ""


def test_imported_pair_stays_together_through_generation_and_export(tmp_path):
    files = pair_files()
    students = list(csv.reader(io.StringIO(files[STUDENTS_FILE])))[1:]
    for row in students:
        row[-1] = 'Use visual cues'
    files[STUDENTS_FILE] = _csv_text(STUDENTS_FILE, students)
    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services))
    assert _post_bundle(client, make_bundle(files=files)).status_code == 200
    for instructor_id in ('00301', '00302'):
        saved = client.patch(f'/api/instructors/{instructor_id}', json={
            'primary_color_id': 1, 'secondary_color_id': 2,
            'primary_style_id': 1, 'secondary_style_id': 2,
            'can_teach_babies': 0, 'can_teach_adults': 0,
            'can_teach_adapted': 1, 'is_team_captain': 0,
        })
        assert saved.status_code == 200
    generated = client.post('/api/generate', json={'selected_session_ids': [], 'assignment_choice': 'reassign'})
    assert generated.status_code == 200, generated.text
    matches = generated.json()['matches']
    assert len(matches) == 1
    assert matches[0]['type'] == 'pair'
    assert {matches[0]['swimmer_1_id'], matches[0]['swimmer_2_id']} == {'00101', '00102'}
    from pathlib import Path
    with (Path(services.state.last_job_dir) / 'classes_filled.csv').open(encoding='utf-8', newline='') as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 1
    assert rows[0]['class_id'] == '00201'
    assert {rows[0]['swimmer_1_id'], rows[0]['swimmer_2_id']} == {'00101', '00102'}
    assert rows[0]['instructor_id'] in {'00301', '00302'}


@pytest.mark.parametrize('problem', [
    'oversized', 'duplicate_membership', 'conflicting_class', 'missing_class_id', 'unknown_status',
])
def test_ambiguous_groups_fail_before_selected_sources_change(tmp_path, problem):
    files = pair_files()
    classes = list(csv.reader(io.StringIO(files[CLASSES_FILE])))[1:]
    links = list(csv.reader(io.StringIO(files[PAIRINGS_FILE])))[1:]
    if problem == 'oversized':
        links.append(['00103', '00201', '', '', '', 'active'])
    elif problem == 'duplicate_membership':
        extra = list(classes[0])
        extra[0] = '00202'
        classes.append(extra)
        links.append(['00101', '00202', '', '', '', 'active'])
    elif problem == 'missing_class_id':
        links[1][1] = ''
    elif problem == 'unknown_status':
        links[1][-1] = 'unknown'
    else:
        classes[1][6] = '05:30 PM'
    files[CLASSES_FILE] = _csv_text(CLASSES_FILE, classes)
    files[PAIRINGS_FILE] = _csv_text(PAIRINGS_FILE, links)
    services = _test_services(tmp_path)
    result = _post_bundle(TestClient(server.create_app(services)), make_bundle(files=files))
    assert result.status_code == 400, result.text
    assert services.state.settings['last_selected_files']['classes'] == ''


def test_no_active_links_never_falls_back_to_assigning_arbitrary_students(tmp_path):
    files = _complete_files()
    files[PAIRINGS_FILE] = _csv_text(PAIRINGS_FILE)
    services = _test_services(tmp_path)
    result = _post_bundle(TestClient(server.create_app(services)), make_bundle(files=files))
    assert result.status_code == 200
    row = _selected_csv(services, 'classes')[0]
    assert row['swimmer_1_id'] == row['swimmer_2_id'] == row['instructor_id'] == ''
    assert any('missing active enrollment' in w for w in result.json()['warnings'])


def test_unassigned_pair_export_preserves_booked_ids(tmp_path):
    from solvers.python_cpsat.engine.data_loader import Class
    from solvers.python_cpsat.engine.phase3_explainability import generate_output_csv

    group = Class('00201', 'Monday', '16:00', '16:30', None, '00101', '00102')
    result = generate_output_csv([], {'00201': group}, str(tmp_path / 'result.csv'))
    assert result.iloc[0]['swimmer_1_id'] == '00101'
    assert result.iloc[0]['swimmer_2_id'] == '00102'
    assert result.iloc[0]['instructor_id'] == ''


def test_multi_instructor_ids_survive_missing_display_names(tmp_path):
    files = pair_files()
    row = list(csv.reader(io.StringIO(files[CLASSES_FILE])))[1]
    row[2:4] = ["00301,00302", ""]
    files[CLASSES_FILE] = _csv_text(CLASSES_FILE, [row])
    client = TestClient(server.create_app(_test_services(tmp_path)))
    assert _post_bundle(client, make_bundle(files=files)).is_success
    prompt = client.post("/api/generate", json={})
    assert prompt.status_code == 409
    assignment, = prompt.json()["existing_assignments"]
    assert assignment["instructors"] == [["00301", ""], ["00302", ""]]
    assert client.post("/api/generate", json={"assignment_choice": "keep"}).status_code == 400
