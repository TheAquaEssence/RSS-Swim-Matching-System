"""Local swimmer assessments: linking, dated reconciliation, versions, removal and reuse."""

import json
import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from backend import assessment_store as store
from backend import db, server
from backend.services.assessments import reconcile
from backend.tests.roster_support import _test_services
from backend.tests.test_booking_scope import adjust, client, report, v3  # noqa: F401
from backend.tests.test_eligibility_review import run
from backend.tests.test_slot_selection import POOL, generate, preview
from core.swimmer_types import NON_RESPONSE_SWIMMER_TYPE_ID

URL = "/api/assessments"
TYPES = {"1": "Leader", "2": "Thinker", NON_RESPONSE_SWIMMER_TYPE_ID: "Non-Response / Unknown"}
ROSTER = {sid: dict(swimmer_id=sid, name=name, dob=dob) for sid, name, dob in (
    ("00101", "Sam Lee", "2018-05-01"), ("101", "Sam Lee", "2018-05-01"), ("00102", "Ana Roy", "2019-02-03"))}


def saved(type_id="1", day="", active=1, sid="00101"):
    return {sid: dict(swimmer_id=sid, swimmer_type_id=type_id, assessment_date=day or None, active=active, assessment_id=1)}


def sheet(*rows, header="Student ID,First Name,Last Name,DOB,Swimmer Type,Assessment Date"):
    return "\n".join([header, *rows]) + "\n"


def upload(client, text, apply=False, decisions=None):  # noqa: F811
    response = client.post(URL + "/import", files={"file": ("assessments.csv", text)},
                           data={"decisions": json.dumps(decisions or {}), **({"apply": "1"} if apply else {})})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("before,row,status,writes", [
    ({}, "Leader,", "new", 1),
    (saved("1", "2026-01-01"), "Leader,2026-01-01", "duplicate", 0),
    (saved("1", "2026-01-01"), "Leader,", "duplicate", 0),
    (saved("1"), "Leader,2026-01-01", "dated", 1),
    (saved("1", "2026-01-01"), "Thinker,2026-01-02", "newer", 1),
    (saved("1", "2026-01-01"), "Thinker,2025-12-31", "older", 0),
    (saved("1", "2026-01-01"), "Thinker,2026-01-01", "conflict", 0),
    (saved("1", "2026-01-01"), "Thinker,", "conflict", 0),
    (saved("1"), "Thinker,2026-01-01", "conflict", 0),
    (saved("1", "2026-01-01", active=0), "Leader,2026-01-01", "removed", 0),
    ({}, "Non-Response / Unknown,2026-01-01", "empty", 0),
    ({}, "Mystery,2026-01-01", "invalid", 0),
    ({}, "Leader,2999-01-01", "invalid", 0),
    ({}, "Leader,01/02/2026", "invalid", 0),
])
def test_only_assessment_dates_decide(before, row, status, writes):
    outcomes, entries = reconcile(sheet("00101,,,," + row), ROSTER, before, TYPES)
    assert [o["status"] for o in outcomes] == [status] and len(entries) == writes
    if status in ("conflict", "removed"):
        for use, count in (("file", 1), ("saved", 0)):
            assert len(reconcile(sheet("00101,,,," + row), ROSTER, before, TYPES, {"2": {"use": use}})[1]) == count


def test_an_id_is_never_replaced_by_a_name():
    # 0101 is close to two real IDs and its name matches both. It stays unlinked.
    outcomes, entries = reconcile(sheet("0101,Sam,Lee,2018-05-01,1,"), ROSTER, {}, TYPES, {"2": {"link": "00101"}})
    assert outcomes[0]["status"] == "unmatched" and "candidates" not in outcomes[0] and not entries


def test_missing_id_needs_explicit_confirmation_even_for_one_candidate():
    text = sheet(",ana,ROY,2019-02-03,1,", ",Sam,Lee,2018-05-01,2,", ",Ana,Roy,,1,", ",Ana,Roy,2019-02-04,1,")
    outcomes, entries = reconcile(text, ROSTER, {}, TYPES)
    assert [o["status"] for o in outcomes] == ["suggested", "suggested", "unmatched", "unmatched"] and not entries
    # Duplicate names stay ambiguous, with every exact ID shown.
    assert [o.get("candidates") for o in outcomes[:2]] == [["00102"], ["00101", "101"]]
    outcomes, entries = reconcile(text, ROSTER, {}, TYPES, {"2": {"link": "00102"}, "3": {"link": "00102"}})
    assert [(e["swimmer_id"], e["origin"]) for e in entries] == [("00102", "linked")]
    assert outcomes[1]["status"] == "suggested"


def test_repeated_rows_for_one_swimmer_follow_the_same_rules():
    outcomes, entries = reconcile(sheet("00101,,,,1,2026-01-01", "00101,,,,2,2026-02-01", "00101,,,,1,2026-02-01"),
                                  ROSTER, {}, TYPES)
    assert [o["status"] for o in outcomes] == ["new", "newer", "conflict"]
    assert [e["swimmer_type_id"] for e in entries] == ["2"]


def test_saved_assessments_score_later_imports_and_survive_restart(client):  # noqa: F811
    bundle = v3([{}, {}])
    _, slots = run(client, bundle)
    assert slots[0]["results"]["000201"]["score"] is None
    data = upload(client, sheet("000101,,,,1,2026-01-01", "101,,,,1,"))
    assert [o["status"] for o in data["outcomes"]] == ["new", "unmatched"] and not data["applied"]
    assert client.get(URL).json()["assessments"] == []
    assert upload(client, sheet("000101,,,,1,2026-01-01"), apply=True)["applied"]
    # Staging again picks up the saved assessment, and only its own slot result changes.
    assert adjust(client).status_code == 200
    current = report(client)
    done = generate(client, "/api/weekly/" + current["id"], {"slots": {"0": dict(default="reassign", bookings={}, levels={})}})
    results = done[0]["results"]
    assert results["000201"]["score"] is not None and results["000202"]["score"] is None
    assert all(b["instructor"] for b in results.values())
    assert any("Check the personality assessment" in i["text"] for i in results["000202"]["issues"])
    path = db._db_path
    db.init_db(path)
    entry = store.active()["000101"]
    assert (entry["assessment_date"], entry["origin"]) == ("2026-01-01", "import")
    assert entry["updated_at"][:10] != entry["assessment_date"]


def test_missing_assessments_never_cost_a_place(client):  # noqa: F811
    staff = "\n".join(POOL.splitlines()[:2]) + "\n"
    _, before = run(client, v3([{}, {}]), staff)
    chosen = {cid: b["instructor"] for cid, b in before[0]["results"].items()}
    for sid in ("000101", "000102"):
        store.save([dict(swimmer_id=sid, swimmer_type_id="1", assessment_date="", origin="manual")])
        _, after = run(client, v3([{}, {}]), staff)
        assert {cid: b["instructor"] for cid, b in after[0]["results"].items()} == chosen
        store.delete(sid)


def test_edit_remove_restore_and_permanent_delete(client):  # noqa: F811
    preview(client, v3([{}]))
    one = URL + "/000101"
    assert client.post(URL + "/101", json=dict(swimmer_type_id="1", assessment_date="")).status_code == 400
    assert client.post(one, json=dict(swimmer_type_id=NON_RESPONSE_SWIMMER_TYPE_ID, assessment_date="")).status_code == 400
    assert client.post(one, json=dict(swimmer_type_id="1", assessment_date="")).status_code == 200
    assert client.post(one, json=dict(swimmer_type_id="2", assessment_date="2026-03-01")).status_code == 200
    versions = client.get(one).json()["versions"]
    assert [(v["swimmer_type_id"], v["assessment_date"], v["active"]) for v in versions] == [("2", "2026-03-01", 1), ("1", None, 0)]
    assert client.post(one + "/deactivate").status_code == 200
    assert store.active() == {} and len(client.get(one).json()["versions"]) == 2
    # A repeated file cannot quietly bring back what staff removed.
    assert upload(client, sheet("000101,,,,2,2026-03-01"), apply=True)["saving"] == 0
    assert client.post(one + "/restore", json=dict(assessment_id=versions[1]["assessment_id"])).status_code == 200
    assert store.active()["000101"]["swimmer_type_id"] == "1"
    assert client.request("DELETE", one, json=dict(confirm="101")).status_code == 400
    assert client.request("DELETE", one, json=dict(confirm="000101")).status_code == 200
    assert store.versions("000101") == [] and client.get(one).json()["versions"] == []


def test_store_and_errors_keep_no_names_or_birth_dates(client):  # noqa: F811
    preview(client, v3([{}]))
    roster = report(client)
    assert roster["slots"]
    student = next(iter(json.loads(v3([{}]))["evidence"]["students"]))
    born = student["dob"]["value"]
    text = sheet(f",Synthetic,000101,{born},1,", ",Hidden,Person,2011-01-01,1,")
    data = upload(client, text)
    assert data["outcomes"][0]["candidates"] == ["000101"]
    assert "Hidden" not in json.dumps(data) and born not in json.dumps(data)
    upload(client, text, apply=True, decisions={"2": {"link": "000101"}})
    with closing(sqlite3.connect(db._db_path)) as con:
        stored = json.dumps(con.execute("SELECT * FROM swimmer_assessments").fetchall())
    assert "000101" in stored and born not in stored and "Synthetic" not in stored


def test_single_slot_runs_reuse_saved_assessments(tmp_path, monkeypatch):
    from backend.tests.roster_support import ready_run
    services, api, _ = ready_run(tmp_path, monkeypatch)
    before = api.post("/api/generate", json={"assignment_choice": "reassign"}).json()
    assert before["matches"][0]["assessed_count"] == 0
    store.save([dict(swimmer_id="00101", swimmer_type_id="1", assessment_date="", origin="manual"),
                dict(swimmer_id="101", swimmer_type_id="2", assessment_date="", origin="manual")])
    after = api.post("/api/generate", json={"assignment_choice": "reassign"}).json()
    assert after["matches"][0]["assessed_count"] == 1
    assert TestClient(server.create_app(_test_services(tmp_path / "other"))).get(URL).json()["assessments"] == []


def test_assessments_require_unambiguous_student_ids():
    from backend.services.assessments import read_roster

    with pytest.raises(ValueError, match="duplicate Student IDs"):
        read_roster("swimmer_id,first_name\n01,One\n01,Two\n")
    with pytest.raises(ValueError, match="one Student ID"):
        reconcile("Student ID,swimmer_id,Swimmer Type\n00101,101,1\n", ROSTER, {}, TYPES)


def test_demo_does_not_link_saved_assessments(tmp_path, monkeypatch):
    from pathlib import Path

    services = _test_services(tmp_path)
    api = TestClient(server.create_app(services))
    demo = Path(__file__).resolve().parents[2] / "examples/demo/matching"
    for purpose in ("classes", "swimmers", "instructors", "historical_pairings"):
        response = api.post("/api/pick_file", json=dict(purpose=purpose, selected_path=str(demo / f"{purpose}.csv")))
        assert response.json()["ok"]
    store.save([dict(swimmer_id="00106", swimmer_type_id="1", assessment_date="", origin="manual")])
    assert api.get(URL).json()["assessed"] == 0
    result = api.post("/api/generate", json={}).json()
    assert next(m for m in result["matches"] if m["class_id"] == "00204")["assessed_count"] == 1
