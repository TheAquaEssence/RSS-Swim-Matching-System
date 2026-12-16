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

    # Older student feeds also supplied numeric indicators in this column.
    # Confirmed descriptive capture always takes precedence over those tokens.
    if captured is None and value in {"0", "1"}:
        return value == "1", ""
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
    warnings = []
    for row in csv.DictReader(io.StringIO(swimmers_csv, newline="")):
        notes = (row.get("notes") or "").strip()
        if not notes:
            continue
        label = f"Swimmer {row.get('swimmer_id') or '?'}"
        if not already_reviewed and request_needs_review(notes):
            warnings.append(f"{label}: {_REQUEST_REVIEW}")
        targets = {name for group in parse_notes(notes).values() for name in group}
        if any(names[name] > 1 for name in targets):
            warnings.append(
                f"{label}: review ambiguous instructor request. Multiple instructors share "
                "the requested name. Name-based rules can affect all of them."
            )
        if any(names[name] == 0 for name in targets):
            warnings.append(
                f"{label}: review instructor request. A name has no exact match in the selected pool."
            )
    return warnings
