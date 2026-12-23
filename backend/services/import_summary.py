"""Group what an import recovered, excluded, assumed or still needs, by affected booking.

Every sentence here is fixed text. Source notes and names never enter the summary.
"""

import json

from backend.services.review_actions import corrected_students
from backend.services.slot_review import rows
from backend.services.swimmer_review import member_issues
from backend.services.weekly_matching import slot_folder
from core.program import PROGRAM_MESSAGES

GROUPS = {
    "recovered": "Recovered by the exporter",
    "excluded": "Excluded from matching",
    "resolve": "Resolve before matching",
    "acknowledge": "Acknowledge before finalizing",
    "optional": "Optional review",
    "confirmed": "Confirmed by staff",
}
# code: group, title, source, assumption, action
RULES = {
    "capacity": ("excluded", "Unsupported class size", "Purchased size", "Excluded from matching.",
                 "Only private or semi-private swim lessons are supported."),
    "lesson": ("resolve", "RSS program unknown", "CAT 1 and class title", "Held for review.",
               "Verify this booking before confirming RSS."),
    "conflict": ("resolve", "CAT 1 conflicts with RSS title", "CAT 1 and class title", "Held for review.",
                 "Check the program for this booking before confirming RSS."),
    "category": ("excluded", "Other programs", "CAT 1", "Excluded from RSS matching.", ""),
    "schedule": ("resolve", "Lesson time not verified", "Class schedule", "Held. No time was guessed.",
                 "Confirm the weekdays and start time on the slot."),
    "membership": ("resolve", "Enrollment not verified", "Class roster and enrollment links",
                   "Held. Suggestions are never applied automatically.", "Confirm the existing placement or correct the source."),
    "overlap": ("resolve", "Overlapping slots", "Class schedule", "Only one of the overlapping slots can be selected.",
                "Review the slot selection."),
    "keep_conflict": ("resolve", "Existing assignment not eligible", "Class instructor", "Keep is blocked for this booking.",
                      "Choose Reassign or verify the instructor's profile."),
    "time_adjusted": ("acknowledge", "Lesson time adjusted", "Class schedule", "Matching assumes a 30-minute lesson.",
                      "Check the original and used times, then acknowledge."),
    "support": ("optional", "Adapted requirement", "Special Needs and Disabilities capture",
                "Adapted-qualified staff only.", "Confirm the requirement with verified evidence."),
    "support_unknown": ("optional", "Adapted requirement unknown", "Special Needs and Disabilities capture",
                        "Adapted-qualified staff only.", "Confirm the requirement with verified evidence."),
    "age": ("optional", "Age evidence incomplete", "Date of birth and supplied age",
            "Every qualification the possible age needs is required.", "Correct the date of birth or age."),
    "pair_age": ("optional", "Booked pair's age difference", "Date of birth and supplied age",
                 "The existing pair stays together.", "Check that the pair is still suitable."),
    "type": ("optional", "Purchased booking type unknown", "Class size", "No private priority on tied claims.",
             "Correct the class size at the source."),
    "assignment": ("optional", "Instructor sources disagree", "Class instructor and enrollment link",
                   "The Classes assignment is used.", "Check which instructor is correct at the source."),
    "days": ("optional", "Several weekdays", "Class schedule", "One instructor covers every listed weekday.",
             "Check that the instructor is available on each day."),
}
READS = {
    "Special Needs": "Adapted-qualified staff only.", "Disabilities": "Adapted-qualified staff only.",
    "DOB and Age": "Every qualification the possible age needs is required.",
    "Size": "Booking type unknown. No private priority.", "Enrollment": "Held until the placement is confirmed.",
    "instructor_id": "No existing assignment is assumed.", "Class history": "No lesson count is assumed.",
}
CORRECTED = {"age": "Age corrected", "dob": "Date of birth corrected",
             "swimmer_type_id": "Personality assessment corrected", "has_special_needs": "Adapted requirement confirmed",
             "history": "Teaching history corrected"}


def _codes(root, slot):
    """List each concern as (code, booking)."""
    for cid in slot.get("held_rosters", {}):
        yield "membership", cid
    for cid, entry in slot.get("schedules", {}).items():
        if slot.get("problem") in PROGRAM_MESSAGES:
            continue
        if entry["problem"]:
            yield "schedule", cid
        elif entry["reason"]:
            yield "time_adjusted", cid
        elif len(entry["applied"]["days"]) > 1:
            yield "days", cid
    booked = {cid: ids for cid, ids in slot.get("membership", slot.get("blocked_members", {})).items() if ids}
    if slot.get("problem") in PROGRAM_MESSAGES:
        yield from ((slot["problem"], cid) for cid in booked)
        return
    if slot.get("overlaps"):
        yield from (("overlap", cid) for cid in booked)
    for cid, choice in slot.get("choices", {}).items():
        if choice == "keep" and cid in slot.get("conflicts", {}):
            yield "keep_conflict", cid
    for cid, kind in slot.get("types", {}).items():
        if kind == "unknown":
            yield "type", cid
    yield from (("assignment", cid) for cid in slot.get("linked_instructors", {}))
    if "membership" not in slot:
        return
    folder = slot_folder(root, slot)
    students = corrected_students(folder, slot)
    for row in rows(folder / "classes.csv"):
        cid = row["class_id"]
        if cid not in booked:
            continue
        for code, _, facts in member_issues(row, students):
            code = code.split("/")[0]
            # A failed or missing read restricts staff. It never says that the swimmer has a need.
            yield "support_unknown" if code == "support" and facts[0] == "unknown" else code, cid


def _changes(report, adjustments):
    """Name each confirmed change and the bookings it covers."""
    places = {cid: slot["index"] for slot in report["slots"]
              for cid in {**slot.get("schedules", {}), **slot.get("membership", {}), **slot.get("held_rosters", {})}}

    def at(ids):
        return [[places[cid], cid] for cid in ids if cid in places]

    yield "RSS program confirmed for this import", at(adjustments.get("lessons", {}))
    yield "Lesson time confirmed", at(adjustments.get("times", {}))
    yield "Shared weekday start confirmed", at(adjustments.get("uniform", []))
    yield "Placement confirmed", at(adjustments.get("placements", {}))
    yield "Teaching history changed for this run", [
        [slot["index"], cid] for slot in report["slots"] for cid, ids in slot.get("membership", {}).items()
        if set(ids) & {e["swimmer_id"] for e in report.get("history_edits", [])}]
    for field, title in CORRECTED.items():
        yield title, [[slot["index"], cid] for slot in report["slots"] for cid, ids in slot.get("membership", {}).items()
                      if any(field in slot.get("corrections", {}).get(sid, {}) for sid in ids)]


def booking_counts(slots):
    """Place every listed booking with swimmers in exactly one of three counts."""
    counts = dict(usable=0, held=0, excluded=0)
    for slot in slots:
        held = slot.get("held_rosters", {})
        booked = {cid for cid, ids in slot.get("membership", slot.get("blocked_members", {})).items() if ids}
        if slot["status"] == "unsupported" and not slot.get("lesson"):
            counts["excluded"] += len(booked | held.keys())
        elif "membership" not in slot:
            counts["held"] += len(booked | held.keys())
        else:
            counts["held"] += len(held)
            counts["usable"] += len(booked - held.keys())
    return counts


def _retry_evidence(root):
    path = root / "evidence.json"
    return json.loads(path.read_text(encoding="utf-8")).get("retry") if path.exists() else None


def retry_result(root):
    """Return the exporter's one grouped pass. Nothing here retries or contacts the source."""
    retry = _retry_evidence(root)
    return retry and dict(
        outcome=retry["outcome"], records_without_id=retry["records_without_id"],
        files=[dict(file=name, **{key: tally[key] for key in ("records", "eligible", "recovered", "unresolved")})
               for name, tally in retry["files"].items()])


def _retry(root, report):
    retry = _retry_evidence(root)
    if not retry:
        return
    recovered = retry["totals"]["recovered"]
    if recovered:
        yield dict(group="recovered", code="retry_recovered", title="Failed reads recovered in the exporter's retry pass",
                   count=recovered, source="Exporter retry", assumption="", action="", bookings=[])
    failed: dict[str, list] = {}
    for item in retry["unresolved"]:
        if item["field"] == "Skill Level":
            continue
        failed.setdefault("Past enrollment" if item["field"].startswith("Past enrollment") else item["field"], []).append(item)
    for field, items in sorted(failed.items()):
        ids = {item["record_id"] for item in items}
        bookings = [[slot["index"], cid] for slot in report["slots"]
                    for cid, members in {**slot.get("membership", slot.get("blocked_members", {})),
                                         **{c: h["ids"] for c, h in slot.get("held_rosters", {}).items()}}.items()
                    if (items[0]["record_type"] == "class" and cid in ids)
                    or (items[0]["record_type"] == "student" and ids & set(members))]
        yield dict(group="optional", code="retry_unresolved",
                   title=("Instructor" if field == "instructor_id" else field) + " could not be read", count=len(items),
                   source="Exporter retry", assumption=READS.get(field, "No lesson count is assumed."),
                   action="Export again or confirm the value here.", bookings=bookings)


def groups(root, report, adjustments):
    """Return the non-empty groups in order, each item with its affected bookings."""
    found: dict[str, list] = {key: [] for key in GROUPS}
    for item in _retry(root, report):
        found[item.pop("group")].append(item)
    for entry in report.get("import_summary", []):
        found["excluded"].append(dict(code=entry["code"], title=entry["text"][0].upper() + entry["text"][1:],
                                      count=entry["count"], source="", assumption="", action="", bookings=[]))
    affected: dict[str, list] = {}
    for slot in report["slots"]:
        for code, cid in dict.fromkeys(_codes(root, slot)):
            affected.setdefault(code, []).append([slot["index"], cid])
    for code, (group, title, source, assumption, action) in RULES.items():
        if code in affected:
            item = dict(code=code, title=title, count=len(affected[code]), source=source,
                        assumption=assumption, action=action, bookings=affected[code])
            found[group].append(item)
    for title, bookings in _changes(report, adjustments):
        if bookings:
            found["confirmed"].append(dict(code="confirmed", title=title, count=len(bookings), source="Staff",
                                           assumption="", action="", bookings=bookings))
    return [dict(code=key, title=title, items=found[key]) for key, title in GROUPS.items() if found[key]]
