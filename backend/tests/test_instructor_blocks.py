"""Staff blocks are mandatory on every path. Notes are only shown, never acted on, saved or reported."""

import csv
import io
import json
from types import SimpleNamespace

import pytest

from backend import block_store, db
from backend.jackrabbit_bundle import STUDENTS_FILE
from backend.tests.roster_support import _post_bundle, _v2_students, make_bundle, ready_run
from backend.tests.test_booking_scope import adjust, client, edit, report  # noqa: F401
from backend.tests.test_history_runs import A, B, finish, only, start
from backend.tests.test_review_actions import apply, propose
from backend.tests.test_slot_selection import roster, selection
from frontend.xai_dashboard.what_if import WhatIfEngine
from solvers.python_cpsat.engine.hard_constraints import collect_hard_constraint_violations

ALICE, BOB = "00301", "00302"
NOTE = "SyntheticNoteMarker <b>never Bob</b>"
LESSON = ("swimmer_id,instructor_id,session,num_sessions,history_version,evidence,slot_start,role,class_id\n"
          "01000000,00302,Spring,,1,actual,2026-06-29T16:00,regular,\n")


def block(client, base, *ids, sid=A):  # noqa: F811
    return propose(client, base, "correct", {"0": ["000000"]}, swimmer=sid, field="blocked_instructors", value=" ".join(ids))


def regenerate(client, base, index=0):  # noqa: F811
    slot = report(client)["slots"][index]
    return apply(client, base, propose(client, base, "regenerate", {str(index): list(slot["results"])}))[index]


def begun(client, history=LESSON):  # noqa: F811
    db.import_history_csv(history)
    current = start(client, roster([1]))
    return "/api/weekly/" + current["id"], finish(client, current, [0])


def test_blocking_the_protected_instructor_replaces_them_and_lasts(client):  # noqa: F811
    base, (slot,) = begun(client)
    assert only(slot)["instructor"] == BOB and only(slot)["origin"] == "continuity"
    plan = block(client, base, BOB)
    assert not block_store.active()
    apply(client, base, plan, False)
    assert not block_store.active()
    slot, = apply(client, base, block(client, base, BOB))
    assert block_store.active() == {A: [BOB]} and slot["blocks"] == {A: [BOB]}
    assert slot["stale"] and "staff blocked" in slot["invalid"]["000000"]
    booking = only(regenerate(client, base))
    assert booking["instructor"] not in ("", BOB)
    assert "continuity_blocked_by_staff" in {i["code"] for i in booking["issues"]}
    # Staff cannot move the swimmer back by hand.
    refused = client.post(base + "/review", json=dict(
        version=report(client)["version"], action="manual", scope={"0": ["000000"]}, instructor=BOB))
    assert refused.status_code == 400 and "staff blocked" in refused.json()["error"]
    # A later import applies the same block without staff doing anything.
    slot, = finish(client, start(client, roster([1])), [0])
    assert only(slot)["instructor"] not in ("", BOB)


def test_removing_or_undoing_a_block_restores_the_match(client):  # noqa: F811
    base, _ = begun(client)
    apply(client, base, block(client, base, BOB))
    regenerate(client, base)
    apply(client, base, block(client, base))
    assert not block_store.active() and only(regenerate(client, base))["instructor"] == BOB
    apply(client, base, block(client, base, ALICE, BOB))
    assert block_store.active() == {A: [ALICE, BOB]}
    apply(client, base, propose(client, base, "undo", {}))
    assert not block_store.active() and not report(client)["slots"][0]["blocks"]


def test_a_failed_save_leaves_no_block_behind(client, monkeypatch):  # noqa: F811
    from backend.services import review_actions
    base, _ = begun(client)
    plan = block(client, base, BOB)

    def fail(*_):
        raise OSError
    monkeypatch.setattr(review_actions, "checkpoint", fail)
    assert client.post(base + "/confirm", json=dict(token=plan["token"], apply=True)).status_code == 409
    assert not block_store.active() and not report(client)["slots"][0].get("blocks")


def test_a_lock_and_an_imported_keep_conflict_until_staff_resolve_them(client):  # noqa: F811
    base, _ = begun(client)
    scope = {"0": ["000000"]}
    apply(client, base, propose(client, base, "lock", scope))
    slot, = apply(client, base, block(client, base, BOB))
    assert only(slot)["lock"] and only(slot)["instructor"] == BOB and slot["invalid"]
    assert not propose(client, base, "finalize", scope)["eligible"]
    assert only(regenerate(client, base))["instructor"] not in ("", BOB)

    block_store.replace({A: ["00300"]})
    current = start(client, roster([1], existing=True))
    body = selection(current["slots"], [0], "keep")
    reviewed = client.post(f"/api/weekly/{current['id']}/choices", json=body).json()
    assert reviewed["totals"]["blocked"] == 1 and "staff blocked" in reviewed["slots"][0]["conflicts"]["000000"]


def test_a_block_reaches_every_slot_of_the_swimmer_and_survives_an_adjustment(client):  # noqa: F811
    bundle = json.loads(roster([1, 1, 1]))
    for name, text in bundle["files"].items():
        if "pairings" in name:
            bundle["files"][name] = text.replace(B, A)
    db.import_history_csv(LESSON)
    current = start(client, json.dumps(bundle))
    base = "/api/weekly/" + current["id"]
    finish(client, current, [0])
    slots = apply(client, base, block(client, base, BOB))
    assert [slot["blocks"] for slot in slots] == [{A: [BOB]}, {A: [BOB]}, {}]
    regenerate(client, base)
    # Staging the import again keeps the result and the block.
    assert adjust(client, times={"000002": None}).status_code == 200
    current = report(client)
    assert [s["blocks"] for s in current["slots"]] == [{A: [BOB]}, {A: [BOB]}, {}]
    assert only(current["slots"][0])["instructor"] not in ("", BOB)
    done = finish(client, current, [1])
    assert only(done[1])["instructor"] not in ("", BOB)


def test_a_block_saved_elsewhere_stops_older_results(client):  # noqa: F811
    base, _ = begun(client)
    block_store.replace({A: [BOB]})
    stale = client.post(base + "/review", json=dict(version=report(client)["version"], action="lock", scope={"0": ["000000"]}))
    assert stale.status_code == 409 and "Preview the import again" in stale.json()["error"]


def test_a_finalized_slot_keeps_its_confirmed_match(client):  # noqa: F811
    base, _ = begun(client, history=LESSON.replace(BOB, "00303"))
    scope = {"0": ["000000"]}
    apply(client, base, propose(client, base, "acknowledge", scope, issue="all"))
    assert apply(client, base, propose(client, base, "finalize", scope))[0]["finalized"]
    plan = block(client, base, "00303")
    assert not plan["eligible"] and plan["excluded"][0]["reason"] == "Finalized"


def test_every_qualified_instructor_blocked_leaves_the_booking_open_with_the_reason(client):  # noqa: F811
    base, _ = begun(client)
    pool = report(client)["pool"]
    apply(client, base, block(client, base, *pool))
    booking = only(regenerate(client, base))
    assert not booking["instructor"] and "blocked for this booking" in booking["reason"]


@pytest.mark.parametrize("value", ["00999", "Bob", "00302;"])
def test_only_instructors_in_the_pool_can_be_blocked(client, value):  # noqa: F811
    base, _ = begun(client)
    refused = client.post(base + "/review", json=dict(
        version=report(client)["version"], action="correct", scope={"0": ["000000"]}, swimmer=A,
        field="blocked_instructors", value=value))
    assert refused.status_code == 400 and not block_store.active()


def test_a_single_run_obeys_a_block_for_either_partner_and_final_validation_agrees(tmp_path, monkeypatch):
    services, api, _ = ready_run(tmp_path, monkeypatch)

    def run(choice="reassign"):
        return api.post("/api/generate", json=dict(assignment_choice=choice)).json()

    first = run()["matches"][0]["instructor_id"]
    block_store.replace({"00102": [first]})
    done = run()
    assert all(m["instructor_id"] != first for m in done["matches"]) and (done["matches"] or done["unassigned"])
    job = services.state.last_job_dir.rsplit("/", 1)[-1]
    opened = api.post("/api/weekly/from-run/" + job).json()
    assert opened["slots"][0]["blocks"] == {"00102": [first]}



def test_final_validation_and_alternatives_refuse_a_blocked_match():
    profile = dict(instructor_id=BOB, can_teach_babies=True, can_teach_adults=True, can_teach_adapted=True)
    swimmer = SimpleNamespace(swimmer_id=A, age=8, age_needs=None, has_special_needs=False, blocked_instructors={BOB})
    match = dict(type="individual", swimmer_id=A, instructor_id=BOB)
    found = collect_hard_constraint_violations([match], [swimmer], [SimpleNamespace(**profile)])
    assert [v.code for v in found] == ["BLOCK"]
    engine = WhatIfEngine.__new__(WhatIfEngine)
    student = dict(age=8, has_special_needs=False, swimmer_type_id="1", blocked_instructors=[BOB])
    assert engine.check_constraints(student, profile) == ["blocked by staff"]


def with_note(bundle):
    def change(rows):
        rows[1][rows[0].index("Notes")] = NOTE
        rows[1][rows[0].index("Notes Capture Status")] = "captured"
    return edit(bundle, STUDENTS_FILE, change)


def test_notes_are_shown_but_change_nothing_and_are_never_stored(client, tmp_path):  # noqa: F811
    db.import_history_csv(LESSON)

    def run(bundle):
        current = start(client, bundle)
        slot, = finish(client, current, [0])
        return slot["results"], client.get(f"/api/weekly/{current['id']}/notes")

    plain, empty = run(roster([1]))
    assert empty.json() == {"available": True, "notes": {}, "names": {A: "Ada, Jr. Example"}}
    noted, shown = run(with_note(roster([1])))
    assert noted == plain
    assert shown.json()["notes"] == {A: {"text": NOTE}} and shown.headers["cache-control"] == "no-store"
    current = report(client)
    assert "SyntheticNoteMarker" not in json.dumps(current)
    for kind in ("assignment", "analysis", "unassigned"):
        for extension in ("csv", "pdf"):
            content = client.get(f"/api/weekly/{current['id']}/reports/{kind}.{extension}",
                                 params=dict(version=current["version"])).content
            assert b"SyntheticNoteMarker" not in content
    assert not [p for p in tmp_path.rglob("*") if p.is_file() and b"SyntheticNoteMarker" in p.read_bytes()]


def test_single_run_notes_reach_its_review_and_no_file(tmp_path, monkeypatch):
    services, api, files = ready_run(tmp_path, monkeypatch)
    header, student = csv.reader(io.StringIO(_v2_students("captured", "blank", notes=NOTE)))
    sid = student[header.index("Student ID")]
    old, *students = csv.reader(io.StringIO(files[STUDENTS_FILE], newline=""))
    out = io.StringIO(newline="")
    csv.writer(out).writerows([header, *([*(row[:-2]), NOTE if row[0] == sid else "", "", "captured" if row[0] == sid
                                          else "failed", "blank"] for row in students)])
    assert old == header[:-2]
    posted = _post_bundle(api, make_bundle(version=2, files={**files, STUDENTS_FILE: out.getvalue()}))
    assert posted.status_code == 200, posted.text
    assert "SyntheticNoteMarker" not in posted.text
    assert api.post("/api/generate", json=dict(assignment_choice="reassign")).status_code == 200
    job = services.state.last_job_dir.rsplit("/", 1)[-1]
    opened = api.post("/api/weekly/from-run/" + job).json()
    shown = api.get(f"/api/weekly/{opened['id']}/notes").json()
    assert shown["available"] and shown["notes"][sid] == {"text": NOTE}
    assert shown["names"][sid] and shown["notes"].keys() <= shown["names"].keys()
    assert all(note == {"text": "", "unread": True} for other, note in shown["notes"].items() if other != sid)
    assert not [p for p in tmp_path.rglob("*") if p.is_file() and b"SyntheticNoteMarker" in p.read_bytes()]
