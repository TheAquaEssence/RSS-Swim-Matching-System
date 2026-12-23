"""Resolve each swimmer's evidence for one booking and explain what needs review."""

import csv
import io

from backend.csv_import import SWIMMERS_INTERNAL_HEADERS
from core import age
from core.rss_level import LEVELS, Level, booked_level, describe, resolve, resolve_booking, unpack

# Level choices are local to one booking, so they never reach the source files.
REVIEW_HEADERS = [*SWIMMERS_INTERNAL_HEADERS, "level_review", "level_source", "level_options"]
SUPPORT_FIELDS = {"special_needs": "Special Needs", "disabilities": "Disabilities"}


def current_level(records):
    """Read the level staff confirmed. Other statuses never supply one."""
    if not records:
        return "", "current RSS unconfirmed"
    if any(r["status"] == "failed" for r in records):
        return "", "RSS capture incomplete"
    active = {r["level"] for r in records if r["status"] == "current"}
    if len(active) > 1:
        return "", "multiple unfinished RSS levels"
    if not active:
        if any(r["status"] == "completed" for r in records):
            return "", "completed RSS only"
        return "", "non-RSS evidence"
    level = active.pop()
    if level not in LEVELS:
        raise ValueError("Confirm an RSS level from 1 to 12.")
    return str(level), ""


def correct_field(student, field, value):
    if field in ("age", "dob"):
        age.correct(student, field, value)
    else:
        student[field] = value
        if field == "has_special_needs":
            student["support_evidence"] = "confirmed"


def members_of(booking):
    return [sid for key in ("swimmer_1_id", "swimmer_2_id") if (sid := (booking.get(key) or "").strip())]


def _level(student, booking, records):
    if records:
        value, problem = current_level(records)
        if problem:
            return Level(None, "staff", hold=problem)
        return Level(int(value), "confirmed", (int(value),))
    return resolve(unpack(student.get("rss_evidence")), booking["class_id"], booking.get("class_name", ""))


def review_students(students, classes, corrections=None, levels=None, *, confirmed=False):
    """Apply staff corrections, then choose levels with both partners in view.

    A week saved before levels carried a source keeps the levels staff confirmed then.
    """
    corrections, levels = corrections or {}, levels or {}
    by_id = {}
    for student in students:
        row = {key: student.get(key) or "" for key in REVIEW_HEADERS}
        sid = row["swimmer_id"]
        for field, value in corrections.get(sid, {}).items():
            if field not in ("history", "skill_level"):
                correct_field(row, field, value)
        by_id[sid] = row
    for booking in classes:
        found = {}
        for sid in members_of(booking):
            if sid in by_id:
                records = levels.get(sid, [])
                saved = by_id[sid]["skill_level"]
                if confirmed and saved and not by_id[sid]["level_source"] and not by_id[sid]["rss_evidence"]:
                    records = [dict(status="current", level=int(saved))]
                if "skill_level" in corrections.get(sid, {}):
                    records = [dict(status="current", level=int(corrections[sid]["skill_level"]))]
                found[sid] = _level(by_id[sid], booking, records)
        for sid, item in resolve_booking(found).items():
            by_id[sid].update(
                skill_level="" if item.level is None else str(item.level),
                level_review=item.review if item.source != "staff" else item.hold,
                level_source=item.source, level_options=item.options,
            )
    return list(by_id.values())


def level_facts(students):
    """What staff see beside each level choice."""
    return {
        row["swimmer_id"]: dict(
            level=row["skill_level"], source=row["level_source"], options=row["level_options"],
            text=describe(row["level_source"], row["skill_level"], row["level_options"]) or row["level_review"],
        )
        for row in students if row.get("level_source")
    }


def resolve_source_levels(swimmers_csv, classes_csv):
    """Use the same evidence for a single selected slot. Reviewed files are left alone."""
    students = list(csv.DictReader(io.StringIO(swimmers_csv.lstrip("\ufeff"), newline="")))
    if not any(row.get("rss_evidence") for row in students) or any(row.get("level_source") for row in students):
        return None
    confirmed = {row["swimmer_id"]: row for row in students if not row.get("rss_evidence")}
    classes = list(csv.DictReader(io.StringIO(classes_csv.lstrip("\ufeff"), newline="")))
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=REVIEW_HEADERS)
    writer.writeheader()
    levels = {sid: [dict(status="current", level=int(row["skill_level"]))]
              for sid, row in confirmed.items() if row.get("skill_level")}
    writer.writerows(review_students(students, classes, levels=levels))
    return output.getvalue()


def _support(row):
    """Name the source field without repeating what it says."""
    evidence = row.get("support_evidence", "")
    if evidence == "confirmed":
        return None
    needs = row.get("has_special_needs", "").strip().casefold()
    status = dict(part.split(":", 1) for part in evidence.split(",") if ":" in part)
    populated = [label for key, label in SUPPORT_FIELDS.items() if status.get(key) == "captured"]
    failed = [label for key, label in SUPPORT_FIELDS.items() if status.get(key) == "failed"]
    missing = [label for key, label in SUPPORT_FIELDS.items() if status.get(key) == "not_captured"]
    problem = "".join((
        f" Data capture failed for {' and '.join(failed)}." if failed else "",
        f" {' and '.join(missing)} not in this export." if missing else "",
    ))
    if needs in ("1", "1.0", "true", "yes", "y"):
        source = f" Source: {' and '.join(populated)}." if populated else ""
        return "required", "Adapted-qualified instructor required." + source + problem
    if not needs:
        return "unknown", "Adapted requirement unknown. Adapted-qualified staff only." + (
            problem or " No verified evidence.")
    return None


AGE_TEXT = {
    "invalid_dob": "Date of birth does not fit the class dates.",
    "age_conflict": "Date of birth and supplied age disagree. Matching uses the date of birth "
                    "and every qualification either source requires.",
    "age_failed": "Data capture failed for age. Baby and adult qualifications required.",
    "age_unknown": "Age unknown. Baby and adult qualifications required.",
}


def _age_text(flag, row):
    if flag == "age_fallback":
        reference = row.get("age_reference_date")
        precision = row["age_precision"].replace("decimal_years", "decimal years")
        return (f"No usable date of birth. Matching uses the supplied age, recorded in {precision}"
                + (f" on {reference}." if reference else ". Reference date unknown."))
    return AGE_TEXT.get(flag)


def member_issues(booking, students):
    """List evidence concerns as (code, text, facts). None of them blocks a safe assignment."""
    by_id = {row["swimmer_id"]: row for row in students}
    found, facts = [], []
    for sid in members_of(booking):
        row = by_id.get(sid)
        if not row:
            continue
        item = age.assess(row, booking)
        facts.append(item)
        for flag in item.concerns:
            if text := _age_text(flag, row):
                found.append((f"age/{sid}/{flag}", f"{sid} · {text}",
                              [row.get("dob"), row.get("age"), item.needs_baby, item.needs_adult]))
        if support := _support(row):
            found.append((f"support/{sid}", f"{sid} · {support[1]}", [support[0], row.get("support_evidence")]))
        level, source = row.get("skill_level", ""), row.get("level_source", "")
        if level and (text := describe(source, level, row.get("level_options", ""))):
            found.append((f"level/{sid}", f"{sid} · {text}", [level, source, row.get("level_options")]))
        elif level and source == "confirmed" and booked_level(booking.get("class_name")) not in (None, int(level)):
            found.append((f"level/{sid}", f"{sid} · Staff confirmed RSS {level}. The class name states another level.",
                          [level, source]))
    if len(facts) == 2:
        gap = age.pair_gap(*facts)
        if gap:
            text = ("Booked swimmers are more than two years apart. The existing booking can continue."
                    if gap == "over" else "Age difference between the booked swimmers could not be verified.")
            found.append((f"pair_age/{gap}", text, [gap, *([f.low, f.high] for f in facts)]))
    return found


def evidence_warnings(swimmers_csv, classes_csv):
    """Explain the same concerns in a single-slot run."""
    students = list(csv.DictReader(io.StringIO(swimmers_csv.lstrip("\ufeff"), newline="")))
    rows = [{key: row.get(key) or "" for key in REVIEW_HEADERS} for row in students]
    classes = csv.DictReader(io.StringIO(classes_csv.lstrip("\ufeff"), newline=""))
    return [f"Booking {booking['class_id']} · {text}" for booking in classes if booking.get("class_id")
            for _, text, _ in member_issues(booking, rows)]
