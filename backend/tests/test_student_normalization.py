"""Synthetic student imports through conversion, fixed rosters and request review."""

import csv
import io
from pathlib import Path

from fastapi.testclient import TestClient

from backend import server
from backend.csv_import import import_students, is_partner_students_csv
from backend.jackrabbit_bundle import STUDENTS_FILE
from backend.services.generation_service import GenerationService
from backend.tests.test_generation_service import _dependencies, _settings
from backend.tests.test_jackrabbit_bundle import (
    _csv_text, _post_bundle, _selected_csv, _test_services, make_bundle,
)
from backend.tests.test_jackrabbit_roster import pair_files
from backend.tests.test_partial_run import complete_profile, mixed_files
from solvers.python_cpsat.engine.data_loader import _coerce_bool
from solvers.python_cpsat.engine.notes_parser import parse_notes


def _student(sid="00101", *, age="7", level="4", notes="", needs=""):
    return [sid, "Test", "Swimmer", "Family", "Active", "", age, "RSS 4", level, notes, needs]


def _rows(text):
    return list(csv.DictReader(io.StringIO(text, newline="")))


def test_details_stay_out_of_requests():
    details = 'avoid Test Coach, "visual cues"\r\nsecond line'
    notes = "never Other Coach; prefer Test Coach"
    text, warnings = import_students(_csv_text(STUDENTS_FILE, [_student(needs=details, notes=notes)]))
    row, = _rows(text)
    assert row["has_special_needs"] == "True"
    assert row["special_needs_details"] == details
    assert row["notes"] == notes
    assert parse_notes(row["notes"]) == {
        "never": ["Other Coach"], "prefer": ["Test Coach"], "avoid": [], "always": [],
    }
    assert all("visual cues" not in warning and "Other Coach" not in warning for warning in warnings)


def test_capture_distinguishes_empty_from_unknown():
    source = _csv_text(STUDENTS_FILE, [_student(), _student("00102"), _student("00103")])
    text, warnings = import_students(source)
    assert all(row["has_special_needs"] == "" for row in _rows(text))
    assert any("Special Needs" in warning and "review" in warning.lower() for warning in warnings)

    text, _ = import_students(source, special_needs_capture={"00101": True, "00102": False})
    assert [row["has_special_needs"] for row in _rows(text)] == ["False", "", ""]


def test_absent_and_truncated_fields_stay_unknown():
    source = "Student ID,Student First Name,Student Last Name,Family,Status,Age,Skill Level,Notes"
    for header in (source, source + ",Special Needs"):
        text, warnings = import_students(header + "\n00101,Test,Swimmer,F,Active,7,4,2\n")
        row, = _rows(text)
        assert row["has_special_needs"] == ""
        assert row["special_needs_details"] == row["notes"] == ""
        assert any("Special Needs" in warning for warning in warnings)


def test_count_is_not_a_request():
    text, warnings = import_students(_csv_text(STUDENTS_FILE, [_student(notes="3", needs="cues")]))
    assert _rows(text)[0]["notes"] == ""
    assert any("notes count" in warning.lower() and "request" in warning.lower() for warning in warnings)


def test_request_review_covers_unsupported_and_mixed_text():
    for note in ("same as last time", "prefer Pat", "avoid Test Coach; any morning instructor"):
        text, warnings = import_students(_csv_text(STUDENTS_FILE, [_student(notes=note)]))
        assert _rows(text)[0]["notes"] == note
        assert any("request" in w.lower() and "review" in w.lower() for w in warnings)
        assert all(note not in warning for warning in warnings)


def test_duplicate_instructor_names_need_review(tmp_path):
    swimmers = tmp_path / "swimmers.csv"
    swimmers.write_text(
        "swimmer_id,first_name,last_name,swimmer_type_id,skill_level,age,has_special_needs,notes\n"
        "00101,Test,Swimmer,8,4,7,False,prefer Test Coach\n", encoding="utf-8",
    )
    instructors = tmp_path / "instructors.csv"
    instructors.write_text(
        "instructor_id,first_name,last_name\n00301,Test,Coach\n00302,Test,Coach\n", encoding="utf-8",
    )
    settings = _settings()
    settings["last_selected_files"].update(swimmers=str(swimmers), instructors=str(instructors))
    service = GenerationService(_dependencies(tmp_path, run_solver=None))
    warnings = []
    assert service._convert_partner_files(settings, tmp_path, {}, warnings, "job_test") is None
    assert any("00101" in w and "ambiguous" in w.lower() and "request" in w.lower() for w in warnings)
    assert all("Test Coach" not in warning for warning in warnings)


def test_internal_booleans_bypass_partner_conversion():
    header = "swimmer_id,first_name,last_name,swimmer_type_id,skill_level,age,has_special_needs,notes"
    for value, expected in (("True", True), ("False", False), ("1", True), ("0", False)):
        source = f"{header}\n00101,Test,Swimmer,8,4,7,{value},\n"
        assert not is_partner_students_csv(source)
        assert _coerce_bool(_rows(source)[0]["has_special_needs"], "has_special_needs", 2) is expected


def test_age_and_level_require_valid_values():
    for age, level in (("", ""), ("invalid", "RSS 5/6"), ("nan", "13"), ("2 yrs, 14 mths", "Babies")):
        text, warnings = import_students(_csv_text(STUDENTS_FILE, [_student(age=age, level=level)]))
        row, = _rows(text)
        assert row["age"] == row["skill_level"] == ""
        assert all(any("Row 2" in w and field in w for w in warnings) for field in ("Age", "skill_level"))
    text, _ = import_students(_csv_text(STUDENTS_FILE, [_student(age="0", level="RSS 1")]))
    assert float(_rows(text)[0]["age"]) == 0
    assert _rows(text)[0]["skill_level"] == "1"


def test_bundle_matches_standalone(tmp_path):
    files = pair_files()
    files[STUDENTS_FILE] = _csv_text(STUDENTS_FILE, [
        _student(age="", level="", needs="visual cues"), _student("00102", notes="prefer Test Coach"),
    ])
    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services))
    response = _post_bundle(client, make_bundle(files=files))
    assert response.status_code == 200
    standalone, warnings = import_students(files[STUDENTS_FILE])
    assert _selected_csv(services, "swimmers") == _rows(standalone)
    assert set(warnings) <= set(response.json()["warnings"])
    assert _rows(standalone)[0]["special_needs_details"] == "visual cues"


def test_second_member_needs_block_unqualified_pair(tmp_path):
    files = pair_files()
    files[STUDENTS_FILE] = _csv_text(STUDENTS_FILE, [
        _student(), _student("00102", needs="visual cues"),
    ])
    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services))
    assert _post_bundle(client, make_bundle(files=files)).status_code == 200
    complete_profile(client, "00301", adapted=0)
    editor = client.get("/api/swimmers/current").json()
    assert client.post("/api/swimmers/current", json={
        "version": editor["version"], "swimmer_id": "00101", "changes": {"has_special_needs": "0"},
    }).is_success
    response = client.post("/api/generate", json={"assignment_choice": "reassign"})
    assert response.status_code == 200
    result = response.json()
    assert len(result["matches"]) == 0
    assert {r["swimmer_id"] for r in result["unassigned"]} == {"00101", "00102"}


def test_incomplete_pair_keeps_ids_and_other_booking(tmp_path):
    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services))
    assert _post_bundle(client, make_bundle(files=mixed_files(None))).status_code == 200
    complete_profile(client, "00301")
    source = tmp_path / "students.csv"
    original = _csv_text(STUDENTS_FILE, [
        _student(needs="0"), _student("00102", age="", level="", needs="0"), _student("00103", needs="0"),
    ])
    source.write_text(original, encoding="utf-8", newline="")
    services.state.settings["last_selected_files"]["swimmers"] = str(source)
    response = client.post("/api/generate", json={"assignment_choice": "reassign"})
    assert response.status_code == 200
    result = response.json()
    assert len(result["unassigned_groups"]) == 1
    group = result["unassigned_groups"][0]
    assert group["ids"] == ["00101", "00102"]
    assert group["missing_information"] == {"00102": ["age", "skill_level"]}
    match, = result["matches"]
    assert match["swimmer_id"] == "00103"
    assert "non_response_swimmer_type" in match["flag_codes"]
    output = Path(services.state.last_job_dir) / "classes_filled.csv"
    pair = next(row for row in _rows(output.read_text(encoding="utf-8")) if row["class_id"] == "00201")
    assert (pair["swimmer_1_id"], pair["swimmer_2_id"], pair["instructor_id"]) == ("00101", "00102", "")
    assert source.read_bytes() == original.encode()


def test_numeric_descriptions_are_retained_in_jackrabbit_text():
    source = _csv_text(STUDENTS_FILE, [_student(needs="0"), _student("00102", needs="1")])
    rows = _rows(import_students(source)[0])
    assert [r["special_needs_details"] for r in rows] == ["0", "1"]
    assert all(r["has_special_needs"] == "True" for r in rows)


def test_edit_standalone_student_without_mutating_original(tmp_path):
    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services))
    original = _csv_text(STUDENTS_FILE, [_student(needs="Cues\r\nwith breaks", notes="prefer Test Coach")])
    source = tmp_path / "students.csv"
    source.write_text(original, encoding="utf-8", newline="")
    services.state.settings["last_selected_files"]["swimmers"] = str(source)
    editor = client.get("/api/swimmers/current")
    assert editor.is_success
    data = editor.json()
    assert data["swimmers"][0]["special_needs_details"] == "Cues\r\nwith breaks"
    saved = client.post("/api/swimmers/current", json={
        "version": data["version"], "swimmer_id": "00101", "changes": {"age": "8"},
    })
    assert saved.is_success
    row, = saved.json()["swimmers"]
    assert row["age"] == "8" and row["notes"] == "prefer Test Coach"
    assert row["special_needs_details"] == "Cues\r\nwith breaks"
    assert source.read_bytes() == original.encode()
    assert Path(services.state.settings["last_selected_files"]["swimmers"]) != source


def test_case_insensitive_exclusion_reports_ambiguous_names():
    from backend.student_conversion import request_warnings

    warnings = request_warnings(
        "swimmer_id,notes\n007,avoid Pat Example\n",
        "instructor_id,first_name,last_name\n01,Pat,Example\n02,PAT,Example\n", already_reviewed=False,
    )
    assert any("ambiguous" in message for message in warnings)
