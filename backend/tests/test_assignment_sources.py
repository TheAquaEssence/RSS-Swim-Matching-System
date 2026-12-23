"""Classes decides the current assignment. Active links only expose disagreement."""

import csv
import io
import json

import pytest

from backend.jackrabbit_bundle import CLASSES_FILE, PAIRINGS_FILE
from backend.tests.test_booking_scope import client, exported, report  # noqa: F401
from backend.tests.test_review_actions import apply, propose
from backend.tests.test_slot_selection import POOL, generate, preview, roster, selection

FIRST = "000000"


def sources(size, classes=None, links=None):
    """Set class and link instructors by booking position."""
    data = json.loads(roster([size]))
    for name, column, values in ((CLASSES_FILE, 2, classes or {}), (PAIRINGS_FILE, 2, links or {})):
        rows = list(csv.reader(io.StringIO(data["files"][name])))
        for index, iid in values.items():
            rows[index + 1][column] = iid
        out = io.StringIO()
        csv.writer(out).writerows(rows)
        data["files"][name] = out.getvalue()
    return json.dumps(data)


def disagreement(booking):
    return [i for i in booking["issues"] if i["code"] == "assignment_disagreement"]


@pytest.mark.parametrize("link", ["", "00301"])
def test_agreement_and_blank_links_keep_without_a_flag(client, link):  # noqa: F811
    base, slots = preview(client, sources(1, {0: "00301"}, {0: link}))
    assert slots[0]["linked_instructors"] == {}
    booking = generate(client, base, selection(slots, [0], "keep"))[0]["results"][FIRST]
    assert (booking["instructor"], booking["lock"], disagreement(booking)) == ("00301", "Keep", [])


def test_disagreement_keeps_classes_and_records_both_sources(client):  # noqa: F811
    base, slots = preview(client, sources(1, {0: "00301"}, {0: "00302"}))
    assert slots[0]["linked_instructors"] == {FIRST: ["00302"]}
    assert any("Classes lists 00301" in w for w in slots[0]["source_messages"])
    booking = generate(client, base, selection(slots, [0], "keep"))[0]["results"][FIRST]
    assert booking["instructor"] == "00301" and booking["original"][0][0] == "00301"
    issue, = disagreement(booking)
    assert issue["level"] == "suggested" and issue["facts"] == [["00301"], ["00302"]]
    assert propose(client, base, "finalize", {"0": [FIRST]})["eligible"]


def test_conflicting_instructor_outside_the_pool_is_reassigned_without_preference(client):  # noqa: F811
    bundle = sources(1, {0: "00900"}, {0: "00304"})
    base, slots = preview(client, bundle)
    review = client.post(base + "/choices", json=selection(slots, [0], "keep")).json()
    slot = review["slots"][0]
    assert slot["choices"] == {FIRST: "reassign"} and review["totals"]["blocked"] == 0
    assert "Reassign set automatically" in slot["conflicts"][FIRST]
    done = generate(client, base, selection(slots, [0], "keep"))[0]["results"][FIRST]
    # Compatibility ties resolve by ID exactly as they do without the link.
    base, slots = preview(client, sources(1))
    plain = generate(client, base, selection(slots, [0]))[0]["results"][FIRST]
    assert done["instructor"] == plain["instructor"] != "00304"
    assert not done["lock"] and done["original"][0][0] == "00900" and "00900" not in report(client)["pool"]
    assert "reassigned" in disagreement(done)[0]["text"]


def test_agreeing_instructor_outside_the_pool_still_needs_a_staff_choice(client):  # noqa: F811
    base, slots = preview(client, sources(1, {0: "00900"}, {0: "00900"}))
    review = client.post(base + "/choices", json=selection(slots, [0], "keep")).json()
    assert review["totals"]["blocked"] == 1 and review["slots"][0]["choices"][FIRST] == "keep"


def test_duplicate_keep_blocks_until_one_is_released(client):  # noqa: F811
    base, slots = preview(client, sources(2, {0: "00301", 1: "00301"}, {1: "00302"}))
    options = selection(slots, [0], "keep")
    assert client.post(base + "/choices", json=options).json()["totals"]["blocked"] == 2
    options["slots"]["0"]["bookings"][FIRST] = "reassign"
    results = generate(client, base, options)[0]["results"]
    assert results["000001"]["instructor"] == "00301" and results["000001"]["lock"] == "Keep"
    assert results[FIRST]["instructor"] not in ("", "00301")


def test_no_replacement_leaves_the_booking_open_through_export(client):  # noqa: F811
    header, coach = POOL.splitlines()[:2]
    base, slots = preview(client, sources(2, {0: "00300", 1: "00900"}, {1: "00301"}), f"{header}\n{coach}\n")
    results = generate(client, base, selection(slots, [0], "keep"))[0]["results"]
    assert results[FIRST]["lock"] == "Keep" and not results["000001"]["instructor"]
    rows = {row["class_id"]: row for row in exported(client)}
    assert rows["000001"]["instructor_id"] == "" and rows[FIRST]["instructor_id"] == "00300"
    # A later manual choice still respects the locked booking.
    client_result = client.post(base + "/review", json=dict(
        version=report(client)["version"], action="manual", scope={"0": ["000001"]}, instructor="00300"))
    assert client_result.status_code == 400


def test_unqualified_classes_instructor_blocks_keep_and_flags_the_link(client):  # noqa: F811
    header, coach = POOL.splitlines()[:2]
    data = json.loads(sources(1, {0: "00300"}, {0: "00301"}))
    name = next(n for n in data["files"] if "tudent" in n)
    rows = list(csv.reader(io.StringIO(data["files"][name])))
    rows[1][10], rows[1][12] = "Synthetic support", "captured"
    out = io.StringIO()
    csv.writer(out).writerows(rows)
    data["files"][name] = out.getvalue()
    fields = header.split(",")
    values = dict(zip(fields, coach.split(","), strict=True))
    staff = "\n".join([header, *(",".join(dict(values, instructor_id=iid, can_teach_adapted=flag)[f] for f in fields)
                                 for iid, flag in (("00300", "0"), ("00302", "1")))]) + "\n"
    base, slots = preview(client, json.dumps(data), staff)
    review = client.post(base + "/choices", json=selection(slots, [0], "keep")).json()
    assert review["totals"]["blocked"] == 1 and "qualification" in review["slots"][0]["conflicts"][FIRST]
    results = generate(client, base, selection(slots, [0]))[0]["results"]
    assert results[FIRST]["instructor"] == "00302" and disagreement(results[FIRST])


def test_disagreement_survives_correction_and_regeneration(client):  # noqa: F811
    base, slots = preview(client, sources(1, {0: "00301"}, {0: "00302"}))
    generate(client, base, selection(slots, [0]))
    done = apply(client, base, propose(client, base, "regenerate", {"0": [FIRST]}))
    booking = done[0]["results"][FIRST]
    assert disagreement(booking) and booking["original"][0][0] == "00301"
