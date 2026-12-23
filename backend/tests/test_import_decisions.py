"""Import decisions, finalization rules and reports for one import with every kind of evidence."""

import csv
import io
import json
from collections import Counter

import pytest

from backend.jackrabbit_bundle import PAIRINGS_FILE
from backend.tests.test_booking_scope import adjust, client, edit, exported, report, v3  # noqa: F401
from backend.tests.test_eligibility_review import ALL, people, pool
from backend.tests.test_history_runs import finish, start  # noqa: F401
from backend.tests.test_review_actions import apply, propose
from backend.tests.test_slot_selection import generate, preview, selection
from data_generation.reconcile_fixed_roster import _pdf_cells


def base(client):  # noqa: F811
    return "/api/weekly/" + report(client)["id"]


def decisions(client):  # noqa: F811
    response = client.get(base(client) + "/import-summary")
    assert response.status_code == 200, response.text
    return {(group["code"], item["code"]): item for group in response.json()["groups"] for item in group["items"]}


def mixed():
    """One time adjustment, one pair, one unknown type, one unverified roster and one unread level."""
    bundle = v3([dict(end="16:45"), dict(members=["000102", "000103"], size=2), dict(size=None, members=["000104"]),
                 dict(roster="failed", members=["000107"]), dict(days=["Tuesday", "Thursday"], same=True, members=["000106"])])
    bundle = people(bundle, s102=dict(dob="2018-01-01"), s103=dict(dob="2012-01-01"), s106=dict(capture="failed"))
    return edit(bundle, PAIRINGS_FILE, lambda found: found.append(["000101", "09999", "", "Other", "Term A", "active"]))


def run_all(client, staff=None):  # noqa: F811
    _, slots = preview(client, mixed(), pool(*(staff or [ALL] * 5)))
    ready = [s["index"] for s in slots if s["status"] == "unprocessed"]
    options = {"slots": {str(i): dict(default="reassign", bookings={}, levels={}) for i in ready}}
    return generate(client, base(client), options)


def holding(slots, cid):
    return next(s for s in slots if cid in s.get("results", {}))


def test_summary_groups_decisions_by_what_staff_must_do(client):  # noqa: F811
    preview(client, mixed(), pool(*[ALL] * 5))
    found = decisions(client)
    assert found["excluded", "other_classes"]["count"] == 1
    assert [cid for _, cid in found["resolve", "membership"]["bookings"]] == ["000204"]
    assert [cid for _, cid in found["acknowledge", "time_adjusted"]["bookings"]] == ["000201"]
    assert [cid for _, cid in found["optional", "pair_age"]["bookings"]] == ["000202"]
    assert [cid for _, cid in found["optional", "type"]["bookings"]] == ["000203"]
    assert [cid for _, cid in found["optional", "days"]["bookings"]] == ["000205"]
    for item in found.values():
        assert item["title"] and (item["source"] or item["code"] in ("other_classes", "archived"))
    text = json.dumps(list(found.values()), default=str)
    # Private text and names stay in the review. Only fixed wording and booking IDs appear here.
    assert "Synthetic" not in text and "000102" not in text and "2018" not in text


def test_summary_follows_confirmed_changes(client):  # noqa: F811
    preview(client, mixed(), pool(*[ALL] * 5))
    assert adjust(client, times={"000201": dict(days=["Monday"], start="16:00")}, placements={"000204": ["000107"]},
                  history=[dict(swimmer_id="000102", instructor_id="00300", session="Old", action="count", count="3")]
                  ).status_code == 200
    found = {item["title"]: item["bookings"] for item in
             next(g for g in client.get(base(client) + "/import-summary").json()["groups"] if g["code"] == "confirmed")["items"]}
    assert {title: [cid for _, cid in rows] for title, rows in found.items()} == {
        "Lesson time confirmed": ["000201"], "Placement confirmed": ["000204"],
        "Teaching history changed for this run": ["000202"]}
    assert ("resolve", "membership") not in decisions(client)


def test_only_required_concerns_block_finalizing(client):  # noqa: F811
    slots = run_all(client)
    first = holding(slots, "000201")
    whole = {str(first["index"]): list(first["results"])}
    levels = {cid: {i["code"].split("/")[0]: i["level"] for i in b["issues"]} for cid, b in first["results"].items()}
    assert levels["000201"]["time_adjusted"] == "required"
    assert levels["000202"]["pair_age"] == "suggested" and levels["000203"]["booking_type_unknown"] == "suggested"
    blocked = propose(client, base(client), "finalize", whole)
    # The unread roster is a hard stop and no acknowledgement can clear it.
    assert not blocked["eligible"]
    apply(client, base(client), propose(client, base(client), "acknowledge", whole, issue="all"))
    still = propose(client, base(client), "finalize", whole)
    assert not still["eligible"] and "000204" in str(still["excluded"])
    # A failed skill read is covered by the class label, so the other slot needs nothing.
    other = holding(slots, "000205")
    codes = {i["code"].split("/")[0]: i["level"] for i in other["results"]["000205"]["issues"]}
    assert codes["level"] == "suggested" and codes["recurring_days"] == "info"
    done = apply(client, base(client), propose(client, base(client), "finalize", {str(other["index"]): ["000205"]}))
    assert done[other["index"]]["finalized"] and not done[first["index"]]["finalized"]


def test_changed_qualification_reopens_only_affected_work(client):  # noqa: F811
    slots = run_all(client, [(), (), (), ("adapted",), ALL])
    other = holding(slots, "000205")
    rest = holding(slots, "000201")["index"]
    index = str(other["index"])
    plan = propose(client, base(client), "lock", {index: ["000205"]})
    locked = apply(client, base(client), plan)
    before = locked[rest]
    held = locked[other["index"]]["results"]["000205"]["instructor"]
    stale = apply(client, base(client), propose(
        client, base(client), "correct", {index: ["000205"]}, swimmer="000106", field="has_special_needs", value="1"))
    fresh = stale[other["index"]]
    assert fresh["stale"] and stale[rest] == before
    if held not in ("00303", "00304"):
        # The lock protects a valid choice only. An unqualified one is invalid on every listed weekday.
        assert "000205" in fresh["invalid"]
    assert not propose(client, base(client), "finalize", {index: ["000205"]})["eligible"]
    done = apply(client, base(client), propose(client, base(client), "regenerate", {index: ["000205"]}))
    result = done[other["index"]]["results"]["000205"]
    assert result["instructor"] in ("00303", "00304") and done[rest] == before
    undone = apply(client, base(client), propose(client, base(client), "undo", {}))
    assert undone[other["index"]]["stale"]


@pytest.mark.parametrize("kind", ["assignment", "analysis", "unassigned"])
def test_reports_reconcile_in_both_formats_and_layouts(client, tmp_path, kind):  # noqa: F811
    slots = run_all(client, [ALL, ALL])
    results = {cid: b for s in slots for cid, b in s.get("results", {}).items()}
    current = report(client)

    def fetch(fmt, **extra):
        response = client.get(f"{base(client)}/reports/{kind}.{fmt}", params=dict(version=current["version"], **extra))
        assert response.status_code == 200, response.text[:200]
        return response

    by_time = list(csv.DictReader(io.StringIO(fetch("csv").text)))
    grouped = list(csv.DictReader(io.StringIO(fetch("csv", layout="instructor").text))) if kind == "assignment" else by_time
    assert sorted(map(str, by_time)) == sorted(map(str, grouped))
    expected = {cid for cid, b in results.items() if kind != "unassigned" or not b["instructor"]}
    assert {r["class_id"] for r in by_time} == expected and len(by_time) == len(expected)
    for row in by_time:
        assert row["instructor_id"] == results[row["class_id"]]["instructor"]
    path = tmp_path / "report.pdf"
    path.write_bytes(fetch("pdf").content)
    text = " ".join(_pdf_cells(path))
    assert f"{len(expected)} booking" in text and all(cid in text for cid in expected)
    rows = {r["class_id"]: r for r in by_time}
    held = rows["000204"]
    assert held["status"] == "Held" and not held["instructor_id"]
    if kind != "unassigned":
        assert (rows["000202"]["swimmer_1_id"], rows["000202"]["swimmer_2_id"]) == ("000102", "000103")
        assert rows["000203"]["booking_type"] == "Unknown" and rows["000205"]["weekday"] == "Tuesday, Thursday"
    if kind == "analysis":
        warnings = {cid: row["warnings"] for cid, row in rows.items()}
        assert "Lesson time adjusted" in warnings["000201"] and "booking type unknown" in warnings["000203"]
        assert "every listed weekday" in warnings["000205"] and "Provisional RSS" in warnings["000205"]
        assert "Lesson time adjusted" in text
    assert "disabilit" not in (fetch("csv").text + text).lower()


def test_individual_schedule_hides_ids_warnings_and_other_staff(client, tmp_path):  # noqa: F811
    slots = run_all(client)
    current = report(client)
    chosen = holding(slots, "000202")["results"]["000202"]["instructor"]
    params = dict(version=current["version"], audience="individual", instructor=current["pool"].index(chosen))
    rows = list(csv.DictReader(io.StringIO(client.get(base(client) + "/reports/assignment.csv", params=params).text)))
    mine = [cid for s in slots for cid, b in s.get("results", {}).items() if b["instructor"] == chosen]
    assert len(rows) == len(mine) and {r["status"] for r in rows} == {"Assigned"}
    assert not {"class_id", "swimmer_1_id", "instructor_id", "warnings", "compatibility"} & rows[0].keys()
    path = tmp_path / "one.pdf"
    path.write_bytes(client.get(base(client) + "/reports/assignment.pdf", params=params).content)
    text = " ".join(_pdf_cells(path))
    assert chosen not in text and not any(cid in text for cid in mine)


def test_selected_scope_keeps_other_slots_unprocessed(client):  # noqa: F811
    _, slots = preview(client, v3([{}, dict(start="17:00", end="17:30")]), pool(ALL))
    done = generate(client, base(client), selection(slots, [0]))
    assert done[0]["results"] and not done[1].get("results")
    assert Counter(r["status"] for r in exported(client)) == {"Assigned": 1, "Pending": 1}
