"""Resolve each swimmer's evidence for one booking and explain what needs review."""

import csv
import io

from backend.csv_import import SWIMMERS_INTERNAL_HEADERS
from core import age

# Keep the staged columns compatible with earlier exports.
REVIEW_HEADERS = [*SWIMMERS_INTERNAL_HEADERS, "level_review", "level_source", "level_options"]
TRUE = {"1", "1.0", "true", "yes", "y"}
SUPPORT_FIELDS = {"special_needs": "Special Needs", "disabilities": "Disabilities"}


def correct_field(student, field, value):
    if field in ("age", "dob"):
        age.correct(student, field, value)
    else:
        student[field] = value
        if field == "has_special_needs":
            student["support_evidence"] = "confirmed"


def members_of(booking):
    return [sid for key in ("swimmer_1_id", "swimmer_2_id") if (sid := (booking.get(key) or "").strip())]


def review_students(students, classes, corrections=None, levels=None, *, confirmed=False):
    """Apply corrections, ignoring legacy skill fields."""
    corrections = corrections or {}
    by_id = {}
    for student in students:
        row = {key: student.get(key) or "" for key in REVIEW_HEADERS}
        sid = row["swimmer_id"]
        for field, value in corrections.get(sid, {}).items():
            if field not in ("history", "skill_level"):
                correct_field(row, field, value)
        by_id[sid] = row
        row.update(skill_level="", level_source="", level_review="", level_options="", rss_evidence="")
    return list(by_id.values())


def member_needs(row, booking):
    """Age and required qualifications over this booking's own lesson dates."""
    facts = age.assess(row, booking)
    recorded = (row.get("has_special_needs") or "").strip()
    adapted = "required" if recorded.casefold() in TRUE else "none" if recorded else "unknown"
    return dict(
        dob=facts.born.isoformat() if facts.born else None,
        # Completed months. Allow for the two decimals kept for display.
        age_months=None if facts.shown is None else int(facts.shown * 12 + 0.07),
        age_source=facts.source,
        needs=[name for name, needed in (("baby", facts.needs_baby), ("adult", facts.needs_adult),
                                         ("adapted", adapted != "none")) if needed],
        adapted=adapted,
    )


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
    if needs in TRUE:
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
