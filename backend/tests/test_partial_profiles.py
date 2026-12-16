"""Saved review profiles for fixed pairs withheld from the solver."""

import csv
from pathlib import Path

from fastapi.testclient import TestClient

from backend import server
from backend.jackrabbit_bundle import STUDENTS_FILE
from backend.tests.test_jackrabbit_bundle import _csv_text, _post_bundle, _test_services, make_bundle
from backend.tests.test_needs_review import DETAILS, EDITOR, REQUEST, save, selected_run
from backend.tests.test_partial_run import complete_profile, mixed_files
from backend.tests.test_student_normalization import _student


def profile(client, sid):
    response = client.get(f"/api/profile/swimmer/{sid}")
    assert response.status_code == 200
    return response.json()["profile"]


def generate(client):
    response = client.post("/api/generate", json={"assignment_choice": "reassign"})
    assert response.status_code == 200
    return response.json()


def test_descriptive_pair_review_edit_and_reopen(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(server, "GENERATE_RATE_LIMIT_SECONDS", 0)
    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services))
    files = mixed_files(None)
    cues = 'never Grace Coach; "private cues", one\r\ntwo'
    support = "private support ☀"
    files[STUDENTS_FILE] = _csv_text(STUDENTS_FILE, [
        _student(age="", needs=cues, notes="prefer Grace Coach"),
        _student("00102", needs=support, notes="never Robin Coach"),
        _student("00103", needs="0"),
    ])
    imported = _post_bundle(client, make_bundle(files=files))
    assert imported.status_code == 200
    complete_profile(client, "00302")
    qualified = client.patch("/api/instructors/00301", json={
        "primary_color_id": 1, "secondary_color_id": 2,
        "primary_style_id": 1, "secondary_style_id": 2,
        "can_teach_babies": 0, "can_teach_adults": 0, "can_teach_adapted": 1,
        "is_team_captain": 0,
    })
    assert qualified.status_code == 200
    source = Path(services.state.settings["last_selected_files"]["swimmers"])
    original = source.read_bytes()
    editor = client.get(EDITOR).json()
    first, second, _ = editor["swimmers"]
    assert first["special_needs_details"] == cues
    assert second["special_needs_details"] == support

    result = generate(client)
    assert [m["swimmer_id"] for m in result["matches"]] == ["00103"]
    group, = result["unassigned_groups"]
    assert group["class_id"] == "00201"
    assert group["ids"] == ["00101", "00102"]
    assert group["missing_information"] == {"00101": ["age"]}
    job = Path(services.state.last_job_dir)
    saved = (job / "profiles.json").read_bytes()
    pair = [profile(client, sid) for sid in group["ids"]]
    assert [p.get("special_needs_details") for p in pair] == [cues, support]
    assert [p["notes"] for p in pair] == ["prefer Grace Coach", "never Robin Coach"]
    assert [p["age"] for p in pair] == [None, 7]
    for swimmer in pair:
        assert swimmer["has_special_needs"] is True
        assert swimmer["swimmer_type_id"] == 8
        assert swimmer["swimmer_type_name"] == "Non-Response / Unknown"
        assert swimmer["missing_information"] == group["missing_information"]
        assert swimmer["flag_codes"] == ["missing_required_information"]
        assert swimmer["class_id"] == "00201"

    edited = client.post(EDITOR, json={
        "version": editor["version"], "swimmer_id": "00101", "changes": {"age": "7"},
    })
    assert edited.status_code == 200
    assert Path(services.state.settings["last_selected_files"]["swimmers"]) != source
    restarted = server.create_application_services(paths=services.paths)
    reopened = TestClient(server.create_app(restarted))
    assert [profile(reopened, sid) for sid in group["ids"]] == pair
    assert reopened.get(EDITOR).json()["swimmers"][0]["special_needs_details"] == cues
    rerun = generate(reopened)
    assert rerun["unassigned"] == []
    match = next(m for m in rerun["matches"] if m["class_id"] == "00201")
    assert [match["swimmer_1_id"], match["swimmer_2_id"]] == group["ids"]
    assert match["instructor_id"] == "00301"
    for before in pair:
        after = profile(reopened, before["swimmer_id"])
        assert after["age"] == 7
        assert "missing_information" not in after
        for key in ("first_name", "last_name", "swimmer_type_name", "skill_level",
                    "special_needs_details", "has_special_needs", "notes"):
            assert after[key] == before[key]
    assert source.read_bytes() == original
    assert (job / "profiles.json").read_bytes() == saved
    for marker in ("private cues", "private support"):
        assert marker not in caplog.text
        assert marker not in str((result, rerun))
        for directory in (job, Path(restarted.state.last_job_dir)):
            for name in ("result.json", "classes_filled.csv", "report.txt", "matching_report.pdf"):
                assert marker.encode() not in (directory / name).read_bytes()


def test_unknown_needs_and_partner_are_independent(tmp_path):
    _, client = selected_run(tmp_path, needs="")
    result = generate(client)
    assert result["matches"] == []
    assert result["unassigned_groups"][0]["missing_information"] == {"0002": ["has_special_needs"]}
    incomplete = profile(client, "0002")
    partner = profile(client, "0001")
    assert incomplete["has_special_needs"] is None
    assert partner["has_special_needs"] is False
    assert incomplete.get("special_needs_details") == DETAILS
    assert incomplete["notes"] == REQUEST
    assert partner["notes"] == partner["special_needs_details"] == ""
    assert partner["swimmer_type_id"] == 1
    assert partner["first_name"] == "First"
    assert partner["last_name"] == "Example"


def test_absent_record_keeps_booking_and_existing_partner(tmp_path):
    _, client = selected_run(tmp_path)
    source = tmp_path / "swimmers.csv"
    with source.open(newline="", encoding="utf-8") as handle:
        header, _, second = csv.reader(handle)
    with source.open("w", newline="", encoding="utf-8") as handle:
        csv.writer(handle).writerows([header, second])
    result = generate(client)
    assert result["matches"] == []
    group, = result["unassigned_groups"]
    assert group["ids"] == ["0001", "0002"]
    assert group["missing_information"] == {"0001": ["swimmer_record"]}
    absent = profile(client, "0001")
    assert absent["name"] == "0001"
    assert absent["has_special_needs"] is None
    assert absent.get("special_needs_details") is None
    assert absent.get("notes") is None
    assert absent["missing_information"] == group["missing_information"]
    partner = profile(client, "0002")
    assert partner.get("special_needs_details") == DETAILS
    assert partner["notes"] == REQUEST
    assert partner["has_special_needs"] is True


def test_optional_columns_can_be_omitted_and_added_during_review(tmp_path):
    _, client = selected_run(tmp_path)
    source = tmp_path / "swimmers.csv"
    source.write_text(
        "swimmer_id,first_name,last_name,age,skill_level,has_special_needs\n"
        "0001,First,Example,7,3,0\n0002,Second,Example,7,,1\n", encoding="utf-8",
    )
    original = source.read_bytes()
    assert generate(client)["matches"] == []
    partial = profile(client, "0002")
    assert partial.get("special_needs_details") == partial.get("notes") == ""
    assert partial["skill_level"] is None
    assert partial["swimmer_type_id"] == 8
    editor = client.get(EDITOR)
    assert editor.status_code == 200
    saved = save(client, editor.json(), notes=REQUEST, special_needs_details=DETAILS, swimmer_type_id="1")
    assert saved.status_code == 200
    second = saved.json()["swimmers"][1]
    assert second["notes"] == REQUEST
    assert second["special_needs_details"] == DETAILS
    assert second["swimmer_type_id"] == "1"
    assert source.read_bytes() == original
