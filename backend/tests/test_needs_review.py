"""Synthetic internal CSVs for current-run editing and saved swimmer review."""

import csv
from pathlib import Path

from fastapi.testclient import TestClient

from backend import server
from backend.tests.test_jackrabbit_bundle import _test_services
from core.profiles.profile_reader import build_profiles


EDITOR = "/api/swimmers/current"
PROFILE = "/api/profile/swimmer/0002"
DETAILS = 'never Test Coach; use "visual", cues\n<example> ☀'
REQUEST = "prefer Test Coach"


def selected_run(tmp_path, *, legacy=False, needs="True"):
    services = _test_services(tmp_path)
    swimmers = tmp_path / "swimmers.csv"
    with swimmers.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["swimmer_id", "first_name", "last_name", "swimmer_type_id",
                         "skill_level", "age", "has_special_needs", "pair_id", "notes"]
                        + ([] if legacy else ["special_needs_details"]))
        writer.writerow(["0001", "First", "Example", "1", "3", "7", "False", "", ""]
                        + ([] if legacy else [""]))
        writer.writerow(["0002", "Second", "Example", "8", "3", "7", needs, "", REQUEST]
                        + ([] if legacy else [DETAILS]))
    classes = tmp_path / "classes.csv"
    classes.write_text(
        "class_id,day_of_week,start_time,end_time,swimmer_1_id,swimmer_2_id,instructor_id\n"
        "0003,Monday,09:00,09:30,0001,0002,\n", encoding="utf-8")
    instructors = tmp_path / "instructors.csv"
    instructors.write_text(
        "instructor_id,first_name,last_name,primary_color_id,secondary_color_id,"
        "primary_style_id,secondary_style_id,is_team_captain,can_teach_NL,"
        "can_teach_babies,can_teach_adults,can_teach_adapted\n"
        "0004,Test,Coach,1,2,1,2,0,1,0,0,1\n", encoding="utf-8")
    services.state.settings["last_selected_files"].update(
        swimmers=str(swimmers), classes=str(classes), instructors=str(instructors),
        historical_pairings="",
    )
    return services, TestClient(server.create_app(services))


def save(client, data, **changes):
    return client.post(EDITOR, json={
        "version": data["version"], "swimmer_id": "0002", "changes": changes,
    })


def test_legacy_edit_reopens_without_changing_unknown_or_source(tmp_path):
    services, client = selected_run(tmp_path, legacy=True, needs="")
    source = tmp_path / "swimmers.csv"
    original = source.read_bytes()
    before = client.get(EDITOR).json()
    response = save(client, before, special_needs_details=DETAILS)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert source.read_bytes() == original
    assert save(client, before, special_needs_details="stale").status_code == 409

    restarted = server.create_application_services(paths=services.paths)
    reopened = TestClient(server.create_app(restarted)).get(EDITOR).json()
    first, second = reopened["swimmers"]
    assert first["special_needs_details"] == ""
    assert first["has_special_needs"] == "0"
    assert second["special_needs_details"] == DETAILS
    assert second["has_special_needs"] == ""
    assert second["notes"] == REQUEST


def test_free_text_and_eligibility_edit_independently(tmp_path):
    services, client = selected_run(tmp_path)
    before = client.get(EDITOR).json()
    assert before["swimmers"][1]["has_special_needs"] == "1"
    changed = "  " + DETAILS * 6 + "  "
    response = save(client, before, special_needs_details=changed)
    assert response.status_code == 200
    copy = Path(services.state.settings["last_selected_files"]["swimmers"])
    saved = copy.read_bytes()
    updated = save(client, response.json(), notes="", has_special_needs="0").json()
    second = updated["swimmers"][1]
    assert second["special_needs_details"] == changed
    assert second["notes"] == ""
    assert second["has_special_needs"] == "0"
    cleared = save(client, updated, special_needs_details="").json()
    assert cleared["swimmers"][1]["special_needs_details"] == ""
    assert copy.read_bytes() == saved


def test_invalid_details_preserve_selection_and_do_not_echo_text(tmp_path):
    services, client = selected_run(tmp_path)
    before = client.get(EDITOR).json()
    for invalid in ([DETAILS], DETAILS * 300, DETAILS + "\x00"):
        response = save(client, before, special_needs_details=invalid)
        assert response.status_code == 400
        assert "visual" not in response.text
    services.state.generate_in_progress = True
    assert save(client, before, special_needs_details=DETAILS).status_code == 409
    assert client.get(EDITOR).json() == before
    assert not list((tmp_path / "data" / "run_edits").glob("*.csv"))


def test_profile_reader_preserves_unknown_and_optional_fields(tmp_path):
    selected_run(tmp_path, needs="")
    swimmers = tmp_path / "swimmers.csv"
    instructors = tmp_path / "instructors.csv"
    profiles = build_profiles(swimmers, instructors)["swimmers"]
    assert profiles["0002"]["has_special_needs"] is None
    assert profiles["0002"]["special_needs_details"] == DETAILS
    assert profiles["0002"]["notes"] == REQUEST
    assert profiles["0001"]["has_special_needs"] is False
    swimmers.write_text(
        "swimmer_id,first_name,last_name,swimmer_type_id,skill_level,age,has_special_needs\n"
        "0002,Second,Example,8,,,1\n", encoding="utf-8")
    partial = build_profiles(swimmers, instructors)["swimmers"]["0002"]
    assert partial["age"] is None and partial["skill_level"] is None
    assert partial["special_needs_details"] == partial["notes"] == ""
    assert partial["has_special_needs"] is True


def test_job_review_survives_restart_and_only_changes_on_rerun(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "GENERATE_RATE_LIMIT_SECONDS", 0)
    services, client = selected_run(tmp_path)
    result = client.post("/api/generate", json={"assignment_choice": "reassign"})
    assert result.status_code == 200
    assert result.json()["summary"]["assigned_swimmers"] == 2
    assert "visual" not in result.text
    job = Path(services.state.last_job_dir)
    for filename in ("classes_filled.csv", "report.txt"):
        assert b"visual" not in (job / filename).read_bytes()
    old = (job / "profiles.json").read_bytes()
    profile = client.get(PROFILE).json()["profile"]
    assert profile.get("special_needs_details") == DETAILS
    assert profile["has_special_needs"] is True
    assert profile["notes"] == REQUEST

    response = save(client, client.get(EDITOR).json(), special_needs_details="New cues")
    assert response.status_code == 200
    restarted = server.create_application_services(paths=services.paths)
    reopened = TestClient(server.create_app(restarted))
    assert reopened.get(PROFILE).json()["profile"] == profile
    rerun = reopened.post("/api/generate", json={"assignment_choice": "reassign"})
    assert rerun.status_code == 200
    assert reopened.get(PROFILE).json()["profile"] == {**profile, "special_needs_details": "New cues"}
    assert (job / "profiles.json").read_bytes() == old
