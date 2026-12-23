"""Check the maintenance projections, stale-edit protection and recovery against the live application."""

import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter

from backend import api_contracts as api, db, maintenance_contracts as wire, server
from backend.services.result_recovery import recover_result
from backend.tests.roster_support import _test_services

DEMO = Path(__file__).parents[2] / "examples" / "demo" / "matching"
TABLES = (
    "personality_colors", "instructor_styles", "swimmer_types", "swimmer_type_color_rankings", "swimmer_type_style_rankings",
)
PROFILES = (
    "instructor_id,first_name,last_name,primary_color_id,secondary_color_id,primary_style_id,"
    "secondary_style_id,is_team_captain,can_teach_babies,can_teach_adults,can_teach_adapted\n"
)


def check(model, response, status=200):
    assert response.status_code == status, response.text
    return TypeAdapter(model).validate_json(response.content, strict=True)


def stale(response):
    check(api.ApiError, response, 409)


@pytest.fixture
def app(tmp_path, monkeypatch):
    """Edit copies only. In a checkout, the bundled tables are the tracked files."""
    monkeypatch.setattr(server, "GENERATE_RATE_LIMIT_SECONDS", 0)
    monkeypatch.setattr(db, "_db_path", None)
    services = _test_services(tmp_path)
    selected = services.state.settings["last_selected_files"]
    copies = tmp_path / "selected"
    copies.mkdir()
    tracked = {}
    for purpose in TABLES:
        source = server.resolve_from_root(selected[purpose])
        tracked[source] = source.read_bytes()
        selected[purpose] = str(shutil.copy(source, copies / f"{purpose}.csv"))
    for source in DEMO.glob("*.csv"):
        tracked[source] = source.read_bytes()
        shutil.copy(source, copies / source.name)
    yield services, TestClient(server.create_app(services))
    assert all(source.read_bytes() == data for source, data in tracked.items())


def select(services, client, *purposes):
    for purpose in purposes:
        path = services.paths.app_data_root / "selected" / f"{purpose}.csv"
        check(api.FileSelected, client.post("/api/pick_file", json={"purpose": purpose, "selected_path": str(path)}))


def import_profiles(client, *rows, accept=None):
    text = PROFILES + "".join(row + "\n" for row in rows)
    plan = check(wire.ProfileImport, client.post(
        "/api/instructors/import/preview", files={"file": ("staff.csv", text)}))
    accepted = accept or [item["instructor_id"] for item in plan["new"]]
    return plan, client.post("/api/instructors/import/apply", json={
        "csv": plan["csv"], "accepted_ids": accepted, "version": plan["version"]})


def test_profiles_keep_literal_ids_and_reject_stale_edits(app):
    _, client = app
    check(wire.LastProfileImport, client.get("/api/instructors/import/last"))
    _, applied = import_profiles(client, "001,Ada,Example,1,2,1,2,0,1,1,", "1,Bo,Example,1,2,1,2,1,1,1,1")
    first = check(wire.ProfileImportResult, applied)
    assert first["created"] == 2
    people = check(wire.InstructorList, client.get("/api/instructors"))["instructors"]
    assert {person["instructor_id"] for person in people} == {"001", "1"}
    ada = next(person for person in people if person["instructor_id"] == "001")
    assert ada["can_teach_adapted"] is None and ada["needs_update"]

    change = {"can_teach_adapted": 1, "expected_updated_at": ada["updated_at"]}
    saved = check(wire.InstructorSaved, client.patch("/api/instructors/001", json=change))["instructor"]
    assert saved["can_teach_adapted"] == 1
    assert saved["updated_at"] != ada["updated_at"]
    stale(client.patch("/api/instructors/001", json=dict(change, can_teach_adapted=0)))
    stale(client.patch("/api/instructors/001", json={"first_name": "No", "expected_updated_at": None}))
    # Older clients send no version and keep their behavior.
    check(wire.InstructorSaved, client.patch("/api/instructors/001", json={"first_name": "Ada"}))
    assert check(wire.StaffingStats, client.get("/api/instructors/stats"))["total"] == 2
    check(wire.PoolReadiness, client.get("/api/instructors/pool-readiness"))
    exported = client.get("/api/instructors/export").content.decode("utf-8-sig")
    assert "\n001," in exported.replace("\r", "")


def test_profile_import_review_binds_to_saved_profiles_and_undoes(app):
    _, client = app
    _, applied = import_profiles(client, "001,Ada,Example,1,2,1,2,0,1,1,1")
    first = check(wire.ProfileImportResult, applied)
    plan, applied = import_profiles(
        client, "001,Ada,Example,2,2,1,2,0,0,1,1", accept=[{"instructor_id": "001", "fields": ["primary_color_id"]}])
    assert {change["field"] for change in plan["changed"][0]["changes"]} == {"primary_color_id", "can_teach_babies"}
    second = check(wire.ProfileImportResult, applied)
    person = check(wire.InstructorList, client.get("/api/instructors"))["instructors"][0]
    assert (person["primary_color_id"], person["can_teach_babies"]) == ("2", 1)
    # The reviewed comparison is out of date once anything was saved.
    stale(client.post("/api/instructors/import/apply", json={
        "csv": plan["csv"], "accepted_ids": ["001"], "version": plan["version"]}))
    assert check(wire.LastProfileImport, client.get("/api/instructors/import/last"))["last_import"]["id"] == second["history_id"]
    undo = check(wire.ProfileUndo, client.post(
        "/api/instructors/import/undo", json={"history_id": second["history_id"]}))
    assert undo["restored"] == 1
    assert check(wire.InstructorList, client.get("/api/instructors"))["instructors"][0]["primary_color_id"] == "1"
    assert client.post("/api/instructors/import/undo", json={"history_id": second["history_id"]}).status_code >= 400
    assert first["history_id"] != second["history_id"]


@pytest.mark.parametrize("purpose", ["personality_colors", "instructor_styles", "swimmer_types"])
def test_reference_tables_reject_stale_saves(app, purpose):
    _, client = app
    table = check(wire.ReferenceTable, client.post("/api/reference_table/load", json={"purpose": purpose}))
    items = [{key: item[key] for key in ("id", "client_key", "fields", "retired") if key in item} for item in table["items"]]
    new = {"client_key": "new-1", "fields": {**dict.fromkeys(table["field_columns"], ""), table["title_field"]: "Synthetic"}}
    body = {"purpose": purpose, "items": [*items, new], "version": table["version"]}
    check(api.Success, client.post("/api/reference_table/save", json=body))
    stale(client.post("/api/reference_table/save", json=body))
    after = check(wire.ReferenceTable, client.post("/api/reference_table/load", json={"purpose": purpose}))
    assert len(after["items"]) == len(items) + 1 and after["version"] != table["version"]


@pytest.mark.parametrize("purpose", ["swimmer_type_color_rankings", "swimmer_type_style_rankings"])
def test_rankings_reject_stale_saves(app, purpose):
    _, client = app
    table = check(wire.Rankings, client.post("/api/rankings_editor/load", json={"purpose": purpose}))
    catalog = [{key: item[key] for key in ("id", "client_key", "name")} for item in table["swimmer_types"][0]["items"]]
    types = [{"id": row["id"], "item_keys": [item["client_key"] for item in reversed(row["items"])]}
             for row in table["swimmer_types"]]
    body = {"purpose": purpose, "items": catalog, "swimmer_types": types, "version": table["version"]}
    check(api.Success, client.post("/api/rankings_editor/save", json=body))
    stale(client.post("/api/rankings_editor/save", json=body))
    after = check(wire.Rankings, client.post("/api/rankings_editor/load", json={"purpose": purpose}))
    assert [i["id"] for i in after["swimmer_types"][0]["items"]] == [
        i["id"] for i in reversed(table["swimmer_types"][0]["items"])]


def test_source_file_and_run_swimmers(app):
    services, client = app
    select(services, client, "classes", "swimmers", "instructors")
    opened = check(wire.SourceProfiles, client.post("/api/instructor_style_color_editor/load", json={}))
    row = opened["instructors"][0]["source_row_number"]
    body = {"source_version": opened["source_version"], "updates": [{"source_row_number": row, "can_teach_babies": False}]}
    saved = check(wire.SourceProfiles, client.post("/api/instructor_style_color_editor/save", json=body))
    assert saved["instructors"][0]["can_teach_babies"] is False
    # The original app already rejects an outdated file as a bad request.
    check(api.ApiError, client.post("/api/instructor_style_color_editor/save", json=body), 400)
    current = check(wire.RunSwimmers, client.get("/api/swimmers/current"))
    assert any(item["swimmer_id"].startswith("0") for item in current["swimmers"])


def test_assessments_preview_versions_and_stale_choices(app):
    services, client = app
    select(services, client, "classes", "swimmers")
    listing = check(wire.Assessments, client.get("/api/assessments"))
    assert listing["assessments"] == []
    swimmers = check(wire.RunSwimmers, client.get("/api/swimmers/current"))["swimmers"]
    sid = swimmers[0]["swimmer_id"]
    chosen, other = (item["id"] for item in listing["types"][:2])
    upload = {"file": ("assessments.csv", f"swimmer_id,swimmer_type_id\n{sid},{chosen}\n")}
    plan = check(wire.AssessmentImport, client.post("/api/assessments/import", data={"decisions": "{}"}, files=upload))
    assert plan["saving"] == 1 and not plan["applied"]
    reviewed = {"decisions": "{}", "apply": "1", "version": plan["version"]}
    assert check(wire.AssessmentImport, client.post("/api/assessments/import", data=reviewed, files=upload))["applied"]
    stale(client.post("/api/assessments/import", data=reviewed, files=upload))

    url = f"/api/assessments/{sid}"
    first = check(wire.AssessmentVersions, client.get(url))["versions"][0]["assessment_id"]
    edit = {"swimmer_type_id": other, "assessment_date": "2026-01-02", "expected_assessment_id": first}
    check(wire.Assessments, client.post(url, json=edit))
    stale(client.post(url, json=edit))
    stale(client.post(url + "/restore", json={"assessment_id": first, "expected_assessment_id": first}))
    stale(client.post(url + "/deactivate", params={"assessment_id": first}))
    versions = check(wire.AssessmentVersions, client.get(url))["versions"]
    assert len(versions) == 2
    check(wire.Assessments, client.post(url + "/deactivate", params={"assessment_id": versions[0]["assessment_id"]}))
    check(wire.Assessments, client.post(url + "/restore", json={
        "assessment_id": first, "expected_assessment_id": versions[0]["assessment_id"]}))
    check(api.ApiError, client.request("DELETE", url, json={"confirm": "wrong"}), 400)
    assert check(wire.Assessments, client.request("DELETE", url, json={"confirm": sid}))["assessments"] == []


def test_history_terms_reject_stale_rename_and_delete(app):
    _, client = app
    text = "swimmer_id,instructor_id,session\n001,01,Fall 2026\n1,01,Fall 2026\n"
    upload = {"file": ("history.csv", text)}
    preview = check(wire.HistoryUpdate, client.post("/api/history/preview", data={"decisions": "{}"}, files=upload))
    assert {row["swimmer_id"] for row in preview["outcomes"]} == {"001", "1"}
    check(wire.HistoryUpdateResult, client.post("/api/history/import", data={"decisions": "{}"}, files=upload))
    term = check(wire.SavedTerms, client.get("/api/sessions"))["sessions"][0]
    url = f"/api/sessions/{term['id']}"
    check(api.Success, client.patch(url, json={"label": "Autumn 2026", "version": term["version"]}))
    stale(client.patch(url, json={"label": "Late", "version": term["version"]}))
    stale(client.delete(url, params={"version": term["version"]}))
    term = check(wire.SavedTerms, client.get("/api/sessions"))["sessions"][0]
    assert (term["label"], term["pairing_count"]) == ("Autumn 2026", 2)
    # Replacing evidence can change a term without changing its label or size.
    with db._connect() as con:
        con.execute("UPDATE pairings SET instructor_id = '02' WHERE session_id = ?", (term["id"],))
        con.commit()
    stale(client.delete(url, params={"version": term["version"]}))
    term = check(wire.SavedTerms, client.get("/api/sessions"))["sessions"][0]
    check(api.Success, client.delete(url, params={"version": term["version"]}))
    assert check(wire.SavedTerms, client.get("/api/sessions"))["sessions"] == []


def test_prior_result_and_explanations_survive_restart(app, tmp_path):
    services, client = app
    check(wire.NoResult, client.get("/api/latest_generation_result"))
    assert check(wire.RunDecisions, client.get("/xai/api/matches"))["matches"] == []
    select(services, client, "classes", "swimmers", "instructors", "historical_pairings")
    assert client.post("/api/generate", json={}).status_code == 200
    prior_response = client.get("/api/latest_generation_result")
    prior = check(wire.PriorResult, prior_response)
    decisions = check(wire.RunDecisions, client.get("/xai/api/matches"))
    assert prior["run"] == decisions["run"] == Path(services.state.last_job_dir).name
    assert [m["instructor_id"] for m in prior["matches"]] == [m["instructor_id"] for m in decisions["matches"]]
    for index, match in enumerate(decisions["matches"]):
        url = f"/xai/api/match/{index}"
        detail = check(wire.DecisionDetail, client.get(url, params={"run": decisions["run"]}))
        assert detail["match"] == match
        check(wire.DecisionAlternatives, client.get(url + "/alternatives", params={"run": decisions["run"]}))
        stale(client.get(url, params={"run": "job_" + "0" * 32}))

    restarted = _test_services(tmp_path)
    restarted.state.last_job_dir = recover_result(restarted.paths.jobs_dir)
    reopened = TestClient(server.create_app(restarted))
    assert reopened.get("/api/latest_generation_result").json() == prior_response.json()
    assert reopened.get("/xai/api/matches").json()["run"] == decisions["run"]
    # A later run changes the indexes. The earlier listing cannot open the wrong booking.
    assert client.post("/api/generate", json={}).status_code == 200
    stale(client.get("/xai/api/match/0", params={"run": decisions["run"]}))
    assert client.get("/xai/api/match/0").status_code == 200


def test_older_results_keep_integer_ids(app):
    services, client = app
    job = services.paths.jobs_dir / ("job_" + "a" * 32)
    job.mkdir(parents=True)
    (job / "result.json").write_text(json.dumps({
        "ok": True, "summary": {}, "result_files": {}, "unassigned": [{"swimmer_id": 7}],
        "matches": [{"type": "individual", "swimmer_id": 5, "instructor_id": 3}]}))
    services.state.last_job_dir = str(job)
    prior = check(wire.PriorResult, client.get("/api/latest_generation_result"))
    assert prior["matches"][0]["swimmer_id"] == 5
    assert check(wire.RunDecisions, client.get("/xai/api/matches"))["unassigned"][0]["swimmer_id"] == 7
    assert check(wire.DecisionDetail, client.get("/xai/api/match/0"))["legacy_scoring"]
