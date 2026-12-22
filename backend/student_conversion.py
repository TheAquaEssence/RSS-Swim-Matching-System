"""Source-specific student fields and operator-only request review."""

import csv
import io
import re
from collections import Counter

from solvers.python_cpsat.engine.notes_parser import parse_notes, request_needs_review


def normalize_needs(
    row: dict, column: str | None, captured: bool | None,
) -> tuple[bool | str, str]:
    """Return eligibility and the independent description, preserving unknowns."""
    raw = row.get(column) if column else None
    if raw is None or captured is False:
        return "", ""
    value = raw.strip()
    if not value:
        return (False if captured is True else ""), ""

    if column.strip().lower().replace("_", " ") in {"has special needs", "adapted"}:
        flag = value.casefold()
        if flag in {"true", "yes", "y", "1"}:
            return True, ""
        if flag in {"false", "no", "n", "0"}:
            return False, ""
        return "", ""
    return True, raw


_REQUEST_REVIEW = (
    "Review the instructor request. Use prefer, always, avoid, no or never with "
    "an exact full name. Separate requests with semicolons. Other wording may be missed."
)


def normalize_request(raw: str | None) -> tuple[str, str | None]:
    """A Jackrabbit list count carries no request text."""
    notes = (raw or "").strip()
    if re.fullmatch(r"[+-]?\d+(?:\.0+)?", notes):
        warning = None
        if any(digit in notes for digit in "123456789"):
            warning = "Notes count only. Review the original instructor requests and enter their text."
        return "", warning
    return notes, _REQUEST_REVIEW if request_needs_review(notes) else None


def request_warnings(swimmers_csv: str, instructors_csv: str, *, already_reviewed: bool) -> list[str]:
    """Check exact names against this run's pool without choosing an instructor."""
    instructors = csv.DictReader(io.StringIO(instructors_csv, newline=""))
    names = Counter(
        f"{row['first_name'].strip()} {row['last_name'].strip()}"
        for row in instructors
        if row.get("first_name") and row.get("last_name")
    )
    exclusion_names = Counter()
    for name, count in names.items():
        exclusion_names[name.casefold()] += count
    warnings = []
    for row in csv.DictReader(io.StringIO(swimmers_csv, newline="")):
        if row.get("adapted_precaution") == "1" and not row.get("has_special_needs", "").strip():
            warnings.append(f"Swimmer {row.get('swimmer_id') or '?'} — support unknown. Use adapted-qualified staff only.")
        notes = (row.get("notes") or "").strip()
        if not notes:
            continue
        label = f"Swimmer {row.get('swimmer_id') or '?'}"
        if not already_reviewed and request_needs_review(notes):
            warnings.append(f"{label}: {_REQUEST_REVIEW}")
        parsed = parse_notes(notes)
        counts = [names[name] for name in parsed["prefer"] + parsed["always"]]
        counts.extend(exclusion_names[name.casefold()] for name in parsed["avoid"] + parsed["never"])
        if any(count > 1 for count in counts):
            warnings.append(
                f"{label}: review ambiguous instructor request. Multiple instructors share "
                "the requested name. Name-based rules can affect all of them."
            )
        if 0 in counts:
            warnings.append(
                f"{label}: review instructor request. A name has no exact match in the selected pool."
            )
    return warnings
