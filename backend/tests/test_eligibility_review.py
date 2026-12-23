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


@pytest.mark.parametrize("change", [
    dict(skills=[]), dict(skills=[skill(3, attained=True)]), dict(capture="failed"),
    dict(skills=[skill(3), skill(4)]), dict(skills=[skill(6)]),
])
def test_legacy_levels_do_not_change_assignment_or_reports(client, change):  # noqa: F811
    base, slots = run(client, people(v3([{}]), s101=change))
    booking = slots[0]["results"]["000201"]
    assert booking["instructor"] and not texts(booking, "level/")
    assert propose(client, base, "finalize", {"0": ["000201"]})["eligible"]
    row, = exported(client, "analysis")
    assert "RSS" not in row["warnings"]
    assert not any("rss" in key for key in exported(client)[0])


def test_pair_ignores_conflicting_levels(client):  # noqa: F811
    bundle = people(v3([dict(members=["000101", "000102"], size=2, name="RSS 4")]),
                    s101=dict(skills=[skill(1)]), s102=dict(skills=[skill(12)]))
    _, slots = run(client, bundle)
    assert slots[0]["results"]["000201"]["instructor"]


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
    assert slot["held"] == 0
    summary = client.get(base + "/import-summary").json()
    assert all(i["code"] != "level_hold" for g in summary["groups"] for i in g["items"])
