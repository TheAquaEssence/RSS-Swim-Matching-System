"""Levels, ages and adapted evidence through import, matching, corrections and reports."""

import csv
import io
import json

import pytest

from backend.jackrabbit_bundle import STUDENTS_FILE
from backend.tests.test_booking_scope import client, exported, report, v3  # noqa: F401
from backend.tests.test_review_actions import apply, propose
from backend.tests.test_slot_selection import POOL, generate, preview

HEADER = POOL.splitlines()[0]


def pool(*staff):
    """One instructor per qualification tuple, in ID order."""
    fields = HEADER.split(",")
    rows = [HEADER]
    for index, qualified in enumerate(staff):
        values = dict(zip(fields, POOL.splitlines()[1].split(","), strict=True), instructor_id=f"0030{index}")
        values.update({f"can_teach_{key}": str(int(key in qualified)) for key in ("babies", "adults", "adapted")})
        rows.append(",".join(values[f] for f in fields))
    return "\n".join(rows) + "\n"


ALL = ("babies", "adults", "adapted")


def skill(level, *, attained=False, class_id=None, started=True, number="000901", subskill=""):
    def day(on):
        return dict(status="captured" if on else "blank", reason="", value="2026-09-01" if on else None,
                    original="09/01/2026" if on else None)
    return dict(skill_record_id=number, program="Ready Set Swim", level_label=f"RSS {level}", subskill_label=subskill,
                date_started=day(started), date_tested=day(False), date_attained=day(attained), class_id=class_id,
                class_link="captured" if class_id else "blank", is_subskill=bool(subskill))


def people(bundle, **changes):
    """Edit synthetic students. Keys are the last three digits of the ID with an s prefix."""
    data = json.loads(bundle)
    rows = list(csv.DictReader(io.StringIO(data["files"][STUDENTS_FILE], newline="")))
    for person, row in zip(data["evidence"]["students"], rows, strict=True):
        for key, value in changes.get("s" + person["student_id"][-3:], {}).items():
            if key == "skills":
                records = [dict(r, skill_record_id=f"{n:06}") for n, r in enumerate(value, 1)]
                person["skills"] = dict(status="complete" if records else "empty", reason="", pages_read=2,
                                        records_expected=len(records), records=records)
            elif key == "capture":
                person["skills"] = dict(status=value, reason="timeout", pages_read=0, records_expected=None, records=[])
            elif key == "dob":
                year, month, day = value.split("-") if value else ("", "", "")
                original = f"{month}/{day}/{year}" if value else None
                person["dob"] = dict(status="captured" if value else "blank", reason="", value=value or None, original=original)
                row["DOB"] = original or ""
            elif key == "age":
                person["reported_age"] = dict(
                    status="captured" if value else "failed", years=value or None, months=None,
                    precision="years" if value else None, original=str(value) if value else None,
                    reference_date=None, reference_date_status="unknown")
                row["Age"] = str(value or "")
            else:
                person[key]["status"] = value
                if key == "special_needs":
                    row["Special Needs Capture Status"] = value
                    row["Special Needs"] = "private detail" if value == "captured" else ""
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=rows[0])
    writer.writeheader()
    writer.writerows(rows)
    data["files"][STUDENTS_FILE] = out.getvalue()
    return json.dumps(data)


def run(client, bundle, staff=POOL, levels=None):  # noqa: F811
    base, slots = preview(client, bundle, staff)
    options = {"slots": {str(i): dict(default="reassign", bookings={}, levels=(levels or {}))
                         for i, slot in enumerate(slots) if slot["status"] in ("ready", "unprocessed")}}
    return base, generate(client, base, options)


def texts(booking, prefix):
    return [i["text"] for i in booking["issues"] if i["code"].startswith(prefix)]


# 144 · RSS evidence


@pytest.mark.parametrize("change,level,phrase", [
    (dict(skills=[]), "4", "No skill records found."),
    (dict(skills=[skill(3, attained=True)]), "4", "All recorded RSS levels are complete."),
    (dict(capture="failed"), "4", "Data capture failed"),
    (dict(skills=[skill(3), skill(4)]), "4", "Other unfinished levels: RSS 3."),
    (dict(skills=[skill(6)]), "4", "Skill records show active RSS 6."),
])
def test_provisional_levels_match_without_acknowledgement(client, change, level, phrase):  # noqa: F811
    base, slots = run(client, people(v3([{}]), s101=change))
    booking = slots[0]["results"]["000201"]
    assert booking["instructor"] and slots[0]["rss"]["000101"]["level"] == level
    text, = texts(booking, "level/")
    assert "Provisional RSS 4 from booked class" in text and phrase in text
    assert propose(client, base, "finalize", {"0": ["000201"]})["eligible"]
    row, = exported(client, "analysis")
    assert "Provisional RSS level" in row["warnings"]


def test_linked_level_wins_without_a_flag_and_subskills_do_not_count(client):  # noqa: F811
    records = [skill(6), skill(4, class_id="000201"), skill(4, class_id="000201"),
               skill(9, class_id="000201", subskill="Kick")]
    _, slots = run(client, people(v3([{}]), s101=dict(skills=records)))
    assert slots[0]["rss"]["000101"] == dict(level="4", source="linked", options="4", text="")
    assert not texts(slots[0]["results"]["000201"], "level/")


def test_unresolved_level_holds_one_booking_and_keeps_the_other(client):  # noqa: F811
    bundle = people(v3([dict(name="Lesson"), {}]), s101=dict(skills=[skill(4), skill(5)]))
    base, slots = run(client, bundle)
    results = slots[0]["results"]
    assert not results["000201"]["instructor"] and results["000202"]["instructor"]
    assert results["000201"]["missing"]["000101"] == ["skill_level", "multiple unfinished RSS levels"]
    assert slots[0]["rss"]["000101"]["options"] == "4,5"
    changed = apply(client, base, propose(client, base, "correct", {"0": ["000201"]}, swimmer="000101",
                                          field="skill_level", value="5"))
    assert changed[0]["rss"]["000101"]["source"] == "confirmed" and not changed[0]["invalid"]
    done = apply(client, base, propose(client, base, "regenerate", {"0": ["000201", "000202"]}))
    assert done[0]["results"]["000201"]["instructor"]


@pytest.mark.parametrize("partner,state", [(5, "assigned"), (3, "confirm"), (9, "limit")])
def test_conflict_is_confirmed_only_when_it_decides_the_pair(client, partner, state):  # noqa: F811
    bundle = people(v3([dict(members=["000101", "000102"], size=2, name="RSS 4")]),
                    s101=dict(skills=[skill(6)]), s102=dict(skills=[skill(partner, class_id="000201")]))
    # The partner's own level is confirmed, so only the first swimmer is uncertain.
    base, slots = run(client, bundle, levels={"000102": [dict(status="current", level=partner)]})
    booking = slots[0]["results"]["000201"]
    assert bool(booking["instructor"]) is (state == "assigned")
    if state == "confirm":
        assert booking["missing"]["000101"][1] == "RSS evidence could change pair eligibility"
        fixed = apply(client, base, propose(client, base, "correct", {"0": ["000201"]}, swimmer="000101",
                                            field="skill_level", value="4"))
        assert not fixed[0]["invalid"]
    elif state == "limit":
        assert booking["reason_code"] == "pair_limits"


def test_a_level_never_carries_into_another_booking(client):  # noqa: F811
    bundle = people(v3([dict(name="RSS 4"), dict(name="RSS 6", start="17:00", end="17:30", members=["000101"])]),
                    s101=dict(skills=[skill(4), skill(6)]))
    _, slots = run(client, bundle)
    assert [slot["rss"]["000101"]["level"] for slot in slots] == ["4", "6"]


# 145 · Age


def test_series_age_restricts_assignment_and_manual_choices(client):  # noqa: F811
    bundle = people(v3([{}]), s101=dict(dob="2008-12-01", age=17))
    staff = pool(("adapted",), ("adults", "adapted"))
    base, slots = run(client, bundle, staff)
    assert slots[0]["results"]["000201"]["instructor"] == "00301"
    current = report(client)
    refused = client.post(base + "/review", json=dict(version=current["version"], action="manual",
                                                      scope={"0": ["000201"]}, instructor="00300"))
    assert refused.status_code == 400


def test_corrected_birth_date_invalidates_a_lock_in_every_slot(client):  # noqa: F811
    bundle = people(v3([{}, dict(start="17:00", end="17:30", members=["000101"])]), s101=dict(dob="2017-01-02", age=9))
    base, slots = run(client, bundle, pool(("adapted",)))
    scope = {str(i): list(slot["results"]) for i, slot in enumerate(slots)}
    apply(client, base, propose(client, base, "lock", scope))
    changed = apply(client, base, propose(client, base, "correct", scope, swimmer="000101", field="dob", value="2024-10-01"))
    assert all(slot["invalid"] and slot["stale"] for slot in changed)
    again = apply(client, base, propose(client, base, "regenerate", scope))
    assert not any(b["instructor"] for slot in again for b in slot["results"].values())


def test_unknown_age_needs_both_and_never_holds(client):  # noqa: F811
    bundle = people(v3([{}]), s101=dict(dob="", age=0))
    _, slots = run(client, bundle, pool(("babies",), ("adults",)))
    booking = slots[0]["results"]["000201"]
    assert booking["reason_code"] == "qualification_failure"
    assert "Data capture failed for age" in texts(booking, "age/")[0]
    _, slots = run(client, bundle, pool(("babies",), ALL))
    assert slots[0]["results"]["000201"]["instructor"] == "00301"


@pytest.mark.parametrize("born,code", [("2020-01-02", None), ("2020-01-03", "over"), ("", "unknown")])
def test_pair_age_gap_warns_without_holding(client, born, code):  # noqa: F811
    bundle = people(v3([dict(members=["000101", "000102"], size=2)]),
                    s101=dict(dob="2018-01-02", age=8), s102=dict(dob=born, age=0),)
    base, slots = run(client, bundle, pool(ALL))
    booking = slots[0]["results"]["000201"]
    assert booking["instructor"]
    assert [i["code"] for i in booking["issues"] if i["code"].startswith("pair_age")] == ([f"pair_age/{code}"] if code else [])
    assert propose(client, base, "finalize", {"0": ["000201"]})["eligible"]


# 146 · Adapted evidence


@pytest.mark.parametrize("special,disabilities,required,phrase", [
    ("blank", "blank", False, None),
    ("captured", "blank", True, "Source: Special Needs."),
    ("blank", "captured", True, "Source: Disabilities."),
    ("failed", "captured", True, "Data capture failed for Special Needs."),
    ("captured", "not_captured", True, "Disabilities not in this export."),
    ("blank", "failed", True, "Adapted requirement unknown."),
    ("not_captured", "blank", True, "Special Needs not in this export."),
])
def test_adapted_sources_are_independent(client, special, disabilities, required, phrase):  # noqa: F811
    bundle = people(v3([{}]), s101=dict(special_needs=special, disabilities=disabilities))
    _, slots = run(client, bundle, pool(("babies", "adults")))
    booking = slots[0]["results"]["000201"]
    assert bool(booking["instructor"]) is not required
    assert booking["reason_code"] == ("qualification_failure" if required else "")
    found = texts(booking, "support/")
    assert bool(found) is required and (not phrase or phrase in found[0])

    base, slots = run(client, bundle, pool(("adapted",)))
    assert slots[0]["results"]["000201"]["instructor"]
    assert propose(client, base, "finalize", {"0": ["000201"]})["eligible"]
    assert "private detail" not in client.get("/api/weekly").text
    for kind in ("assignment", "analysis"):
        assert "private detail" not in str(exported(client, kind))


def test_staff_can_clear_an_unknown_requirement(client):  # noqa: F811
    bundle = people(v3([dict(members=["000101", "000102"], size=2)]), s102=dict(disabilities="failed"))
    base, slots = run(client, bundle, pool(("babies", "adults")))
    assert not slots[0]["results"]["000201"]["instructor"]
    scope = {"0": ["000201"]}
    apply(client, base, propose(client, base, "acknowledge", scope, issue="all"))
    unchanged = apply(client, base, propose(client, base, "regenerate", scope))
    assert not unchanged[0]["results"]["000201"]["instructor"]
    apply(client, base, propose(client, base, "correct", scope, swimmer="000102", field="has_special_needs", value="0"))
    after = apply(client, base, propose(client, base, "regenerate", scope))
    assert after[0]["results"]["000201"]["instructor"]
    assert not texts(after[0]["results"]["000201"], "support/")


def test_import_summary_counts_held_bookings_and_each_unresolved_member(client):  # noqa: F811
    bundle = people(v3([dict(name="Lesson", members=["000101", "000102"], size=2),
                        dict(members=["000103"]), dict(members=["000104"]), dict(members=["000105"])]),
                    s101=dict(skills=[]), s102=dict(skills=[skill(2, attained=True)]),
                    s103=dict(skills=[skill(4, subskill="Synthetic")]),
                    s104=dict(skills=[skill(i, class_id="000203") for i in (3, 4)]),
                    s105=dict(skills=[]))
    base, slots = run(client, bundle)
    slot, = slots
    assert slot["held"] == 3 and slot["assigned_groups"] == 1
    assert slot["rss"]["000105"]["source"] == "booked_empty"
    assert slot["rss"]["000103"]["source"] == "no_parent"
    summary = client.get(base + "/import-summary").json()
    item, = [item for group in summary["groups"] for item in group["items"] if item["code"] == "level_hold"]
    assert item["count"] == 3
    assert item["breakdown"]["bookings"] == {"empty + nonempty": 1, "nonempty": 2}
    assert sum(item["breakdown"]["members"].values()) == 4
    for reason in ("verified empty history", "completed RSS only", "no parent skill records",
                   "multiple unfinished levels linked to booking"):
        assert "1 " + reason in item["assumption"]
    assert "00010" not in item["assumption"]
