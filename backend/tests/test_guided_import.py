"""Synthetic checks for the guided import projections, counts, evidence and operator-facing errors."""

import csv
import io
import json

import pytest

from backend import api_contracts as api, db, maintenance_contracts as wire
from backend.import_contracts import ReconciledSummary
from backend.jackrabbit_bundle import CLASSES_FILE, PAIRINGS_FILE, STUDENTS_FILE
from backend.tests.roster_support import _post_bundle, make_bundle, ready_run
from backend.tests.test_booking_scope import client, edit, report, v3  # noqa: F401
from backend.tests.test_eligibility_review import ALL, people, pool
from backend.tests.test_history_runs import A, B, HEADER, finish, only, rows_of, start
from backend.tests.test_integrated_handoff import handoff, version_1
from backend.tests.test_renderer_contracts import check
from backend.tests.test_slot_selection import POOL, roster

# Text that must never reach an error message.
MARKER = "Zzprivate"


def load(client, bundle, staff=None):  # noqa: F811
    response = client.post("/api/weekly/preview", data={"mode": "shared", "choice": "keep"}, files={
        "bundle": ("export.json", bundle), "profiles": ("pool.csv", staff or pool(ALL, ALL))})
    assert response.status_code == 200, response.text
    return response.json()


def summary(client):  # noqa: F811
    return check(ReconciledSummary, client.get(f"/api/weekly/{report(client)['id']}/import-summary"))


def codes(found):
    return {item["code"]: [cid for _, cid in item["bookings"]] for group in found["groups"] for item in group["items"]}


def test_counts_reconcile_with_every_exported_booking(client):  # noqa: F811
    bundle = handoff()
    load(client, bundle)
    found = summary(client)
    source = list(csv.DictReader(io.StringIO(json.loads(bundle)["files"][CLASSES_FILE])))
    empty = next(i["count"] for g in found["groups"] for i in g["items"] if i["code"] == "empty_zero")
    assert found["counts"] == dict(usable=4, held=1, excluded=0)
    assert sum(found["counts"].values()) + empty == len(source)
    assert found["retry"]["outcome"] == "complete"
    tallies = {f["file"]: (f["eligible"], f["recovered"], f["unresolved"]) for f in found["retry"]["files"]}
    assert tallies == {STUDENTS_FILE: (3, 2, 1), PAIRINGS_FILE: (1, 0, 1)}


def test_other_sizes_and_programs_are_excluded_not_held(client):  # noqa: F811
    load(client, v3([
        dict(), dict(category="RSS, Fall 2026"), dict(category="Swim Team", name="Swim Team"), dict(size=6),
        # Size two with one enrolled swimmer is a normal booking.
        dict(size=2, members=["000190"]),
        # An unconfirmed duration stays usable with a warning.
        dict(end="16:45"),
    ]))
    found = summary(client)
    assert found["counts"] == dict(usable=4, held=0, excluded=2)
    assert "000206" in codes(found)["time_adjusted"]


def test_withdrawn_and_archived_links_never_enroll(client):  # noqa: F811
    bundle = edit(v3([dict()]), PAIRINGS_FILE, lambda rows: rows.append(["000101", "09998", "00301", "", "Winter", "archived"]))
    load(client, bundle)
    found = summary(client)
    assert found["counts"] == dict(usable=1, held=0, excluded=0)
    assert "archived" in codes(found)


@pytest.mark.parametrize("status,code", [("blank", None), ("captured", "support"), ("failed", "support_unknown")])
def test_failed_capture_is_not_an_adapted_classification(client, status, code):  # noqa: F811
    load(client, people(v3([dict()]), s101=dict(special_needs=status)))
    assert {c for c in codes(summary(client)) if c.startswith("support")} == ({code} if code else set())


def test_export_without_retry_evidence_does_not_claim_success(client):  # noqa: F811
    load(client, version_1())
    assert summary(client)["retry"] is None


def test_rejected_replacement_keeps_the_last_valid_import(client):  # noqa: F811
    load(client, v3([dict()]))
    before, counts = report(client), summary(client)
    for bundle, staff in ((MARKER, POOL), (v3([dict()]), "instructor_id\n" + MARKER + "\n")):
        failed = client.post("/api/weekly/preview", data={"mode": "shared", "choice": "keep"}, files={
            "bundle": ("export.json", bundle), "profiles": ("pool.csv", staff)})
        assert failed.status_code == 400 and MARKER not in failed.text
        assert report(client) == before and summary(client) == counts


def test_standalone_projections_and_rejected_replacement(tmp_path, monkeypatch):
    _, client, files = ready_run(tmp_path, monkeypatch)  # noqa: F811
    _post_bundle(client, make_bundle(files=files))
    before = check(api.Settings, client.get("/api/settings"))
    assert before["source_readiness"]["can_generate"]
    check(wire.PoolReadiness, client.get("/api/instructors/pool-readiness"))
    check(wire.SavedTerms, client.get("/api/sessions"))
    check(wire.Assessments, client.get("/api/assessments"))
    assert _post_bundle(client, MARKER).status_code == 400
    broken = tmp_path / f"{MARKER}.csv"
    broken.write_text(f"id,name\n1,{MARKER}\n", encoding="utf-8")
    for purpose in ("classes", "swimmers", "instructors", "historical_pairings"):
        failed = client.post("/api/pick_file", json=dict(purpose=purpose, selected_path=str(broken), require_evidence=True))
        assert failed.status_code == 400 and MARKER not in failed.text, purpose
    assert check(api.Settings, client.get("/api/settings"))["last_selected_files"] == before["last_selected_files"]


def test_operator_errors_never_repeat_file_contents(client):  # noqa: F811
    load(client, v3([dict()]))
    base = "/api/weekly/" + report(client)["id"]
    attempts = {}
    for name, text in {
        "count": HEADER + f"{A},00301,Fall,{MARKER}\n",
        "ids": HEADER + f"{MARKER},{MARKER},Fall,1\n",
        "columns": f"{MARKER},other\n1,2\n",
        "version": f"swimmer_id,instructor_id,session,num_sessions,history_version,evidence,slot_start,role,class_id\n"
                   f"{A},00301,Fall,,{MARKER},actual,{MARKER},regular,\n",
        "start": f"swimmer_id,instructor_id,session,num_sessions,history_version,evidence,slot_start,role,class_id\n"
                 f"{A},00301,Fall,,1,actual,{MARKER},regular,\n",
    }.items():
        form = {"file": (f"{MARKER}.csv", text)}
        attempts["preview " + name] = client.post("/api/history/preview", files=form)
        attempts["import " + name] = client.post("/api/history/import", files=form, data={"decisions": "{}"})
        attempts["one-run " + name] = client.post("/api/weekly/preview", data={
            "mode": "shared", "choice": "keep", "history_source": "csv"}, files={
                "bundle": ("export.json", v3([dict()])), "profiles": ("pool.csv", POOL), "history": ("h.csv", text)})
    form = {"file": (f"{MARKER}.csv", HEADER + f"{A},00301,Fall,1\n")}
    attempts["decisions"] = client.post("/api/history/import", files=form, data={"decisions": MARKER})
    attempts["preview decisions"] = client.post("/api/history/preview", files=form, data={"decisions": MARKER})
    attempts["assessment columns"] = client.post(
        "/api/assessments/import", files={"file": ("a.csv", f"{MARKER}\n{MARKER}\n")}, data={"decisions": "{}"})
    attempts["assessment workbook"] = client.post(
        "/api/assessments/import", files={"file": ("a.xlsx", MARKER)}, data={"decisions": "{}"})
    attempts["assessment decisions"] = client.post(
        "/api/assessments/import", files={"file": ("a.csv", "Student ID,Swimmer Type\n1,Leader\n")}, data={"decisions": MARKER})
    version = report(client)["version"]
    for name, change in {
        "time": dict(times={"000201": dict(days=[MARKER], start=MARKER)}),
        "placement": dict(placements={MARKER: [MARKER]}),
        "lesson": dict(lessons=[MARKER]),
        "history": dict(history=[dict(swimmer_id=MARKER, instructor_id=MARKER, session=MARKER, action="count", count=MARKER)]),
        "profile": dict(profiles={MARKER: {MARKER: "stored"}}),
    }.items():
        attempts["adjust " + name] = client.post(base + "/adjust", json=dict(version=version, **change))
    for name, change in {
        "dob": dict(field="dob", value=MARKER), "age": dict(field="age", value=MARKER),
        "type": dict(field="swimmer_type_id", value=MARKER), "support": dict(field="has_special_needs", value=MARKER),
        "history count": dict(field="history", value=f"00301,{MARKER},{MARKER}"),
        "history parts": dict(field="history", value=MARKER),
    }.items():
        attempts["correct " + name] = client.post(base + "/review", json=dict(
            version=version, action="correct", scope={"0": ["000201"]}, swimmer=A, **change))
    leaks = {name for name, reply in attempts.items() if MARKER in reply.text}
    accepted = {name for name, reply in attempts.items() if reply.status_code == 200}
    assert not leaks, {name: attempts[name].text for name in leaks}
    # Unreadable evidence markers are kept as unverified rows. Everything else is refused.
    assert {name.split()[-1] for name in accepted} == {"version", "start"}


def test_history_and_assessment_projections(client):  # noqa: F811
    load(client, v3([dict()]))
    db.import_history_csv(HEADER + "000101,00300,Fall,7\n")
    text = HEADER + "000101,00300,Fall,9\n000101,00301,Winter,2\n"
    form = {"file": ("history.csv", text)}
    shown = check(wire.HistoryUpdate, client.post("/api/history/preview", files=form))
    assert [o["status"] for o in shown["outcomes"]] == ["conflict", "new"]
    saved = check(wire.HistoryUpdateResult, client.post("/api/history/import", files=form, data={"decisions": "{}"}))
    assert (saved["imported"], saved["unresolved"]) == (1, 1)
    # Repeating the import adds nothing and the undecided value is still the saved one.
    again = check(wire.HistoryUpdate, client.post("/api/history/preview", files=form))
    assert [o["status"] for o in again["outcomes"]] == ["conflict", "duplicate"]
    assert "000101,00300,Fall,7" in db.load_historical_pairings_csv()

    rows = "Student ID,First Name,Last Name,DOB,Swimmer Type,Assessment Date\n,Synthetic,000101,2019-01-02,1,\n"
    form = {"file": ("a.csv", rows)}
    first = check(wire.AssessmentImport, client.post("/api/assessments/import", files=form, data={"decisions": "{}"}))
    row, = first["outcomes"]
    # A name match is only ever offered.
    assert row["status"] == "suggested" and row["candidates"] == ["000101"] and first["saving"] == 0
    linked = {"decisions": json.dumps({str(row["line"]): {"link": "000101"}})}
    assert check(wire.AssessmentImport, client.post("/api/assessments/import", files=form, data=linked))["saving"] == 1
    assert check(wire.Assessments, client.get("/api/assessments"))["assessed"] == 0
    check(wire.AssessmentImport, client.post("/api/assessments/import", files=form, data={**linked, "apply": "1"}))
    assert check(wire.Assessments, client.get("/api/assessments"))["assessed"] == 1


def test_one_run_file_is_isolated_and_repeat_imports_return_to_saved_history(client):  # noqa: F811
    db.import_history_csv(HEADER + f"{A},00301,Winter,3\n{B},00301,Winter,3\n")
    before = db.load_historical_pairings_csv()
    current = start(client, roster([1, 1]), HEADER + f"{A},00302,Fall,5\n", history_source="csv")
    assert current["history_source"] == "csv" and current["history_summary"]["covered"] == 1
    assert only(finish(client, current, [0, 1])[1])["origin"] != "continuity"
    assert db.load_historical_pairings_csv() == before
    repeats = [start(client, roster([1, 1]), history_source="database") for _ in range(2)]
    assert [r["history_source"] for r in repeats] == ["database"] * 2
    assert repeats[0]["history_summary"] == repeats[1]["history_summary"] and repeats[0]["history_summary"]["covered"] == 2


def test_enrollment_links_give_no_credit_and_keep_counted_lessons(client):  # noqa: F811
    db.import_history_csv(HEADER + f"{A},00302,Winter,3\n")
    links = [[A, "09998", "00302", "", "Winter", "archived"], [B, "09997", "00301", "", "Winter", "archived"]]
    current = start(client, edit(roster([1, 1]), PAIRINGS_FILE, lambda rows: rows.extend(links)))
    rows = rows_of(client)
    assert rows[A, "00302", "Winter"]["state"] == "counted" and "3" in rows[A, "00302", "Winter"]["evidence"]
    assert rows[B, "00301", "Winter"]["state"] == "link"
    first, second = finish(client, current, [0, 1])
    assert (only(first)["origin"], only(first)["instructor"]) == ("continuity", "00302")
    assert only(second)["origin"] != "continuity"
