"""Corrections, instructor changes and undo across several lesson dates, through the actual routes."""

import csv
import io
import json

import pytest
from pydantic import TypeAdapter

from backend import api_contracts as api
from backend import review_contracts as wire
from backend.jackrabbit_bundle import CLASSES_FILE, PAIRINGS_FILE, STUDENTS_FILE
from backend.services import review_actions
from backend.tests.test_booking_scope import client, edit, report  # noqa: F401
from backend.tests.test_eligibility_review import ALL, pool
from backend.tests.test_review_actions import apply
from backend.tests.test_review_actions import propose as request
from backend.tests.test_slot_selection import generate, preview, roster, selection

FIRST, SECOND = "01000000", "01000001"
# The same pair in September, then from October. Slot 2 holds another swimmer.
PAIR, LATER, OTHER = "000000", "001000", "002000"


def propose(client, base, action, scope, **options):  # noqa: F811
    plan = request(client, base, action, scope, **options)
    return TypeAdapter(api.Proposal).validate_python(plan, strict=False) and plan


def pair_bundle(born=("1/1/2018", "1/1/2018"), ages=("", "")):
    def classes(rows):
        rows[:] = [rows[0], *(r for r in rows[1:] if r[0] in (PAIR, LATER, OTHER))]
        for row in rows[1:]:
            row[9:12] = ["Fall", "9/1/2026", "9/30/2026"] if row[0] == PAIR else ["Fall", "10/1/2026", "12/1/2026"]

    def links(rows):
        rows[:] = [rows[0], *([sid, cid, "", "", "", "active"] for cid in (PAIR, LATER) for sid in (FIRST, SECOND)),
                   ["01002000", OTHER, "", "", "", "active"]]

    def students(rows):
        for row in rows[1:]:
            if row[0] in (FIRST, SECOND):
                index = (FIRST, SECOND).index(row[0])
                row[5], row[6] = born[index], ages[index]

    bundle = roster([2, 1, 1])
    for name, change in ((CLASSES_FILE, classes), (PAIRINGS_FILE, links), (STUDENTS_FILE, students)):
        bundle = edit(bundle, name, change)
    return bundle


def matched(client, bundle=None, staff=None):  # noqa: F811
    base, slots = preview(client, bundle or pair_bundle(), staff or pool(ALL, ALL))
    return base, generate(client, base, selection(slots, range(len(slots))))


BOTH = {"0": [PAIR], "1": [LATER]}


@pytest.mark.parametrize("born,needed", [
    # 2 years 6 months on 1 October 2026, so only the September lessons need the baby qualification.
    ("2024-04-01", [["baby", "adapted"], ["adapted"]]),
    # 18 on 15 October 2026, so only the later lessons need the adult qualification.
    ("2008-10-15", [["adapted"], ["adult", "adapted"]]),
])
def test_second_swimmer_is_checked_on_each_date(client, born, needed):  # noqa: F811
    base, before = matched(client, staff=pool(("adapted",)))
    assert all(slot["assigned_groups"] == 1 for slot in before)
    plan = propose(client, base, "correct", BOTH, swimmer=SECOND, field="dob", value=born)
    changes = [slot["requirements"][0] for slot in plan["slots"]]
    assert [c["booking"] for c in changes] == [PAIR, LATER]
    for change, needs in zip(changes, needed, strict=True):
        partner, corrected = change["members"]
        assert partner["swimmer_id"] == FIRST and partner["before"] == partner["after"]
        assert corrected["swimmer_id"] == SECOND and corrected["before"]["needs"] == ["adapted"]
        assert corrected["after"]["needs"] == needs and corrected["after"]["dob"] == born
    invalid = [bool(slot["proposed"]["invalid"]) for slot in plan["slots"]]
    assert invalid == [len(needs) > 1 for needs in needed]
    # Cancelling keeps every slot, and applying marks both outdated at once without touching the third.
    assert apply(client, base, plan, False) == before
    plan = propose(client, base, "correct", BOTH, swimmer=SECOND, field="dob", value=born)
    after = apply(client, base, plan)
    assert [slot["stale"] for slot in after] == [True, True, False] and after[2] == before[2]
    assert not propose(client, base, "finalize", BOTH)["eligible"]


def test_age_fallback_never_becomes_a_birth_date(client):  # noqa: F811
    base, _ = matched(client, pair_bundle(born=("1/1/2018", ""), ages=("", "")))
    plan = propose(client, base, "correct", BOTH, swimmer=SECOND, field="age", value="2.4")
    for slot in plan["slots"]:
        _, second = slot["requirements"][0]["members"]
        assert second["before"] == dict(dob=None, age_months=None, age_source="unknown",
                                        needs=["baby", "adult", "adapted"], adapted="unknown")
        assert (second["after"]["dob"], second["after"]["age_source"]) == (None, "age")
        assert second["after"]["needs"] == ["baby", "adapted"]
    after = apply(client, base, plan)
    # An age replaces a birth date. It is stored as entered, and no date is worked out from it.
    assert after[0]["corrections"] == {SECOND: {"age": "2.4"}}
    assert plan["fields"][0]["before"] == "" and plan["fields"][0]["after"] == "2.4"


@pytest.mark.parametrize("born,over", [("2016-01-01", False), ("2015-12-31", True)])
def test_gap_of_exactly_two_years_is_allowed(client, born, over):  # noqa: F811
    base, _ = matched(client)
    plan = propose(client, base, "correct", BOTH, swimmer=SECOND, field="dob", value=born)
    for slot in plan["slots"]:
        warnings = {w["code"]: w for w in slot["requirements"][0]["warnings"]}
        assert ("pair_age/over" in warnings) is over
        assert not over or warnings["pair_age/over"]["before"] is None and "two years" in warnings["pair_age/over"]["after"]
        assert not slot["proposed"]["invalid"]


def test_shared_corrections_and_undo_leave_finalized_slots_alone(client):  # noqa: F811
    base, before = matched(client)
    change = dict(swimmer=SECOND, field="dob", value="2017-05-01")
    corrected = apply(client, base, propose(client, base, "correct", BOTH, **change))
    undo = propose(client, base, "undo", {})
    assert [(f["slot"], f["field"], f["before"], f["after"]) for f in undo["fields"]] == [
        (0, "dob", "2017-05-01", "2018-01-01"), (1, "dob", "2017-05-01", "2018-01-01")]
    assert undo["slots"][1]["requirements"][0]["members"][1]["after"]["dob"] == "2018-01-01"
    assert apply(client, base, undo, False) == corrected
    assert apply(client, base, propose(client, base, "undo", {})) == before

    apply(client, base, propose(client, base, "acknowledge", {"0": [PAIR]}, issue="all"))
    final = apply(client, base, propose(client, base, "finalize", {"0": [PAIR]}))
    assert final[0]["finalized"]
    plan = propose(client, base, "correct", BOTH, **change)
    assert plan["eligible"] == 1 and plan["excluded"] == [dict(slot=0, bookings=[PAIR], reason="Finalized")]
    after = apply(client, base, plan)
    assert after[0] == final[0] and after[1]["stale"]
    # Only the later slot has a step to undo. The finalized one keeps its result and its details.
    restored = apply(client, base, propose(client, base, "undo", {}))
    assert restored[0] == final[0] and restored[1] == before[1]


def test_only_a_changed_score_reopens_its_warning(client):  # noqa: F811
    base, _ = matched(client, staff=pool(ALL))
    for scope, sid in ((BOTH, FIRST), ({"2": [OTHER]}, "01002000")):
        apply(client, base, propose(client, base, "correct", scope, swimmer=sid, field="swimmer_type_id", value="2"))
    whole = {"0": [PAIR], "1": [LATER], "2": [OTHER]}
    slots = apply(client, base, propose(client, base, "regenerate", whole))
    fit = f"fit/{FIRST}"

    def state(slot, cid, code):
        return next(i for i in slot["results"][cid]["issues"] if i["code"] == code)["acknowledged"]

    apply(client, base, propose(client, base, "acknowledge", whole, issue="fit"))
    apply(client, base, propose(client, base, "correct", {"0": [PAIR]}, swimmer=FIRST, field="swimmer_type_id", value="3"))
    plan = propose(client, base, "regenerate", {"0": [PAIR], "1": [LATER]})
    first, second = (slot["proposed"] for slot in plan["slots"])
    scores = [s["results"][c]["members"][0]["score"] for s, c in ((slots[0], PAIR), (first, PAIR), (second, LATER))]
    # Both are priority reviews. The lower score alone reopens the first one.
    assert 50 > scores[0] > scores[1] and scores[0] == scores[2]
    assert not state(first, PAIR, fit) and state(second, LATER, fit)
    after = apply(client, base, plan)
    assert state(after[2], OTHER, "fit/01002000")


def test_failed_save_keeps_the_review_and_its_undo(client, monkeypatch):  # noqa: F811
    base, _ = matched(client)
    apply(client, base, propose(client, base, "lock", {"2": [OTHER]}))
    before = report(client)
    plan = propose(client, base, "correct", BOTH, swimmer=SECOND, field="dob", value="2017-05-01")

    def full(*_):
        raise OSError("synthetic full disk")

    with monkeypatch.context() as patch:
        patch.setattr(review_actions, "checkpoint", full)
        failed = client.post(base + "/confirm", json=dict(token=plan["token"], apply=True))
    assert failed.status_code == 409 and "synthetic" not in failed.text
    assert report(client) == before
    # The failed preview cannot be applied later. The earlier step can still be undone.
    assert client.post(base + "/confirm", json=dict(token=plan["token"], apply=True)).status_code == 409
    restored = apply(client, base, propose(client, base, "undo", {}))
    assert not restored[2]["results"][OTHER]["lock"]


def options(client, slot, booking, version=None):  # noqa: F811
    week = report(client)
    return client.get(f"/api/weekly/{week['id']}/alternatives",
                      params=dict(version=version or week["version"], slot=slot, booking=booking))


def test_alternatives_check_both_members_and_name_who_holds_them(client, tmp_path):  # noqa: F811
    staff = pool(("adapted",), ("adults", "adapted"), ("adults", "adapted"), ("adapted",)).splitlines()
    fields = staff[0].split(",")
    row = staff[4].split(",")
    row[fields.index("can_teach_adults")] = ""
    staff[4] = ",".join(row)
    bundle = json.loads(roster([2]))
    rows = list(csv.reader(io.StringIO(bundle["files"][STUDENTS_FILE], newline="")))
    rows[1][5] = "1/1/1990"
    out = io.StringIO()
    csv.writer(out).writerows(rows)
    bundle["files"][STUDENTS_FILE] = out.getvalue()
    base, slots = preview(client, json.dumps(bundle), "\n".join(staff) + "\n")
    slot, = generate(client, base, selection(slots, [0]))
    adult, child = "000000", "000001"
    holder = slot["results"][child]["instructor"]
    apply(client, base, propose(client, base, "lock", {"0": [child]}))
    before = {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()}
    reply = options(client, 0, adult)
    assert reply.status_code == 200, reply.text
    found = TypeAdapter(wire.InstructorOptions).validate_json(reply.content, strict=True)
    by_id = {item["instructor_id"]: item for item in found["instructors"]}
    assert slot["results"][adult]["instructor"] not in by_id
    assert by_id["00300"]["missing"] == ["adult"] and not by_id["00300"]["eligible"] and not by_id["00300"]["unknown"]
    assert by_id["00303"]["unknown"] == ["adult"]
    assert by_id[holder]["booking"] == child and by_id[holder]["locked"]
    assert {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()} == before
    # Every instructor offered here is accepted by the full slot check, and every other one is refused.
    for iid, item in by_id.items():
        body = dict(version=report(client)["version"], action="manual", scope={"0": [adult]}, instructor=iid)
        assert (client.post(base + "/review", json=body).status_code == 200) is (item["eligible"] and not item["locked"])
    assert options(client, 0, adult, "0" * 32).status_code == 409
    assert options(client, 0, "missing").status_code == 400
    assert options(client, 9, adult).status_code == 400
