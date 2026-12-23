"""Group what an import recovered, excluded, assumed or still needs, by affected booking.

Every sentence here is fixed text. Source notes and names never enter the summary.
"""

import json
from collections import Counter

from backend.services.review_actions import corrected_students
from backend.services.slot_review import rows
from backend.services.swimmer_review import member_issues, members_of
from backend.services.weekly_matching import slot_folder
from core.rss_level import HOLDS, booked_level, unpack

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
    "category": ("resolve", "Unknown program category", "Class category", "Held out of matching.",
                 "Confirm the category if it names Ready Set Swim."),
    "schedule": ("resolve", "Lesson time not verified", "Class schedule", "Held. No time was guessed.",
                 "Confirm the weekdays and start time on the slot."),
    "membership": ("resolve", "Enrollment not verified", "Class roster and enrollment links",
                   "Held. Suggestions are never applied automatically.", "Confirm the existing placement or correct the source."),
    "level_hold": ("resolve", "Current RSS level unresolved", "Skill records", "Held until a level is confirmed.",
                   "Confirm the current RSS level."),
    "overlap": ("resolve", "Overlapping slots", "Class schedule", "Only one of the overlapping slots can be selected.",
                "Review the slot selection."),
    "keep_conflict": ("resolve", "Existing assignment not eligible", "Class instructor", "Keep is blocked for this booking.",
                      "Choose Reassign or verify the instructor's profile."),
    "time_adjusted": ("acknowledge", "Lesson time adjusted", "Class schedule", "Matching assumes a 30-minute lesson.",
                      "Check the original and used times, then acknowledge."),
    "level": ("optional", "Provisional RSS level", "Skill records", "The best supported level is used.",
              "Confirm the level if it looks wrong."),
    "support": ("optional", "Adapted requirement", "Special Needs and Disabilities capture",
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
    "Skill Level": "Other level evidence is used if it is reliable.",
    "Size": "Booking type unknown. No private priority.", "Enrollment": "Held until the placement is confirmed.",
    "instructor_id": "No existing assignment is assumed.", "Class history": "No lesson count is assumed.",
}
CORRECTED = {"age": "Age corrected", "dob": "Date of birth corrected", "skill_level": "RSS level corrected",
             "swimmer_type_id": "Personality assessment corrected", "has_special_needs": "Adapted requirement confirmed",
             "history": "Teaching history corrected"}


def _level_reason(student, booking, evidence):
    """Fixed labels only. A complete grid does not guarantee a current level."""
    source = student["level_source"]
    reason = student["level_review"]
    if reason == HOLDS["pair"]:
        return "conflict affecting pair eligibility"
    if source == "empty":
        return "verified empty history"
    if source == "unverified":
        return "no verified skill evidence"
    if source == "failed" and evidence and evidence["capture"] == "complete":
        return "unreadable parent level or attainment status"
    if source == "candidates" and evidence:
        records = evidence["records"]
        linked = {level for level, state, cid in records
                  if level and state in ("started", "unstarted") and cid == booking["class_id"]}
        if len(linked) > 1:
            return "multiple unfinished levels linked to booking"
        if not any(state == "started" for _, state, _ in records):
            return "unstarted candidates only"
        if booked_level(booking["class_name"]):
            return "booked level outside active candidates"
        return "multiple active levels without a unique booked level"
    return reason if reason in HOLDS.values() else "current level unconfirmed"


def _count_levels(counts, missing, booking):
    """Count one capture combination per booking and one reason per missing member."""
    captures = set()
    for student in missing:
        evidence = unpack(student.get("rss_evidence"))
        capture = evidence["capture"] if evidence else None
        captures.add({"complete": "nonempty", "empty": "empty"}.get(capture, "unverified"))
        counts["members"][_level_reason(student, booking, evidence)] += 1
    counts["bookings"][" + ".join(sorted(captures))] += 1


def _codes(root, slot, level_counts):
    """List each concern as (code, booking)."""
    for cid in slot.get("held_rosters", {}):
        yield "membership", cid
    for cid, entry in slot.get("schedules", {}).items():
        if slot.get("category"):
            continue
        if entry["problem"]:
            yield "schedule", cid
        elif entry["reason"]:
            yield "time_adjusted", cid
        elif len(entry["applied"]["days"]) > 1:
            yield "days", cid
    booked = {cid: ids for cid, ids in slot.get("membership", slot.get("blocked_members", {})).items() if ids}
    if slot.get("category"):
        yield from (("category", cid) for cid in booked)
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
    unresolved = {s["swimmer_id"]: s for s in students if not s["skill_level"]}
    for row in rows(folder / "classes.csv"):
        cid = row["class_id"]
        if cid not in booked:
            continue
        missing = [unresolved[sid] for sid in members_of(row) if sid in unresolved]
        if missing:
            _count_levels(level_counts, missing, row)
            yield "level_hold", cid
        yield from ((code.split("/")[0], cid) for code, _, _ in member_issues(row, students))


def _changes(report, adjustments):
    """Name each confirmed change and the bookings it covers."""
    places = {cid: slot["index"] for slot in report["slots"]
              for cid in {**slot.get("schedules", {}), **slot.get("membership", {}), **slot.get("held_rosters", {})}}

    def at(ids):
        return [[places[cid], cid] for cid in ids if cid in places]

    yield "Lesson time confirmed", at(adjustments.get("times", {}))
    yield "Shared weekday start confirmed", at(adjustments.get("uniform", []))
    yield "Placement confirmed", at(adjustments.get("placements", {}))
    yield "Teaching history changed for this run", [
        [slot["index"], cid] for slot in report["slots"] for cid, ids in slot.get("membership", {}).items()
        if set(ids) & {e["swimmer_id"] for e in report.get("history_edits", [])}]
    yield "RSS level confirmed", [
        [slot["index"], cid] for slot in report["slots"] for cid, ids in slot.get("membership", {}).items()
        if any(slot.get("options", {}).get("levels", {}).get(sid) for sid in ids)]
    for field, title in CORRECTED.items():
        yield title, [[slot["index"], cid] for slot in report["slots"] for cid, ids in slot.get("membership", {}).items()
                      if any(field in slot.get("corrections", {}).get(sid, {}) for sid in ids)]


def _retry(root, report):
    path = root / "evidence.json"
    retry = json.loads(path.read_text(encoding="utf-8")).get("retry") if path.exists() else None
    if not retry:
        return
    recovered = retry["totals"]["recovered"]
    if recovered:
        yield dict(group="recovered", code="retry_recovered", title="Failed reads recovered in the exporter's retry pass",
                   count=recovered, source="Exporter retry", assumption="", action="", bookings=[])
    failed: dict[str, list] = {}
    for item in retry["unresolved"]:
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
    level_counts = {"bookings": Counter(), "members": Counter()}
    for slot in report["slots"]:
        for code, cid in dict.fromkeys(_codes(root, slot, level_counts)):
            affected.setdefault(code, []).append([slot["index"], cid])
    for code, (group, title, source, assumption, action) in RULES.items():
        if code in affected:
            item = dict(code=code, title=title, count=len(affected[code]), source=source,
                        assumption=assumption, action=action, bookings=affected[code])
            if code == "level_hold":
                item["breakdown"] = level_counts
                captures, reasons = (
                    ", ".join(f"{count} {label}" for label, count in sorted(section.items()))
                    for section in (level_counts["bookings"], level_counts["members"])
                )
                item["assumption"] += (f" Skill histories of unresolved members by booking — {captures}."
                                       f" Reasons by member — {reasons}.")
            found[group].append(item)
    for title, bookings in _changes(report, adjustments):
        if bookings:
            found["confirmed"].append(dict(code="confirmed", title=title, count=len(bookings), source="Staff",
                                           assumption="", action="", bookings=bookings))
    return [dict(code=key, title=title, items=found[key]) for key, title in GROUPS.items() if found[key]]
