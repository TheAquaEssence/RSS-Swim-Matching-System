"""Reduce selected evidence without treating enrollment or file order as teaching."""

import csv
import io
import re
from collections import defaultdict
from datetime import datetime

from core.roster_scope import validate_csv_shape

COUNTS = ["swimmer_id", "instructor_id", "session", "num_sessions"]
FIELDS = COUNTS + ["history_version", "evidence", "slot_start", "role", "class_id"]
COUNTED = frozenset({"actual", "scheduled", "reported"})
MAX_LISTED_ROWS = 20
AMBIGUOUS = "Ambiguous teaching history: unreliable instructor order, continuity skipped"
INSUFFICIENT = "Insufficient teaching history: no comparable lesson evidence, continuity skipped"


class HistoryConflict(ValueError):
    """A stored count or origin needs operator review before import."""


def history_csv(rows, *, extended=True):
    output = io.StringIO()
    writer = csv.DictWriter(output, FIELDS if extended else COUNTS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


def numbered_rows(text):
    """Pair each record with its spreadsheet row. A blank line keeps its number."""
    rows = csv.reader(io.StringIO(text, newline=""))
    names = next(rows, [])
    for number, values in enumerate(rows, 2):
        if values:
            yield number, dict(zip(names, values, strict=False))


def _row_list(numbers):
    """Name rows without repeating any value from them."""
    numbers = sorted(numbers)
    shown = ", ".join(map(str, numbers[:MAX_LISTED_ROWS]))
    more = len(numbers) - MAX_LISTED_ROWS
    return ("row " if len(numbers) == 1 else "rows ") + shown + (f" and {more} more" if more > 0 else "")


def _faults(row, term):
    """Explain what stops a row from naming one past relationship."""
    found = [f"{key} missing or not numeric" for key in COUNTS[:2]
             if not re.fullmatch("[0-9]+", (row.get(key) or "").strip())]
    return found + ([] if term else ["session (term) missing"])


def _archived(row):
    return row.get("status", "archived").strip().lower() == "archived"


def enrollment_rows(text):
    for _, row in numbered_rows(text):
        if _archived(row) and not _faults(row, row.get("session", "").strip()):
            yield dict(swimmer_id=row["swimmer_id"].strip(), instructor_id=row["instructor_id"].strip(),
                       session=row["session"].strip(), history_version="1",
                       evidence="enrollment", class_id=row.get("class_id", "").strip())


def link_problems(rows):
    """Return how many archived links cannot be used, with a message for each reason.

    ``rows`` pairs each record of the original file with its row number.
    """
    invalid, reasons = set(), defaultdict(list)
    for number, row in rows:
        if _archived(row):
            for reason in _faults(row, row.get("session", "").strip()):
                invalid.add(number)
                reasons[reason].append(number)
    return len(invalid), [
        f"Archived links skipped, {reason}: {len(numbers)} ({_row_list(numbers)} of the pairings file). "
        "Correct them at the source and import again." for reason, numbers in reasons.items()]


def excluded_rows(text):
    """Explain rows that a history file may contain but that never describe past teaching."""
    active = [n for n, row in numbered_rows(text) if row.get("status", "").strip().lower() == "active"]
    proposed = [n for n, row in numbered_rows(text) if row.get("evidence") == "proposal"]
    return [f"{label} excluded from history: {len(numbers)} ({_row_list(numbers)})."
            for label, numbers in (("Active enrollment rows", active), ("Proposal rows", proposed)) if numbers]


def history_records(csv_text, *, default_session=None):
    """Group canonical events by the existing database relationship key.

    One error lists every unusable row by number and never repeats a value.
    """
    validate_csv_shape(io.StringIO(csv_text, newline=""), "History")
    reader = csv.DictReader(io.StringIO(csv_text, newline=""))
    fields = set(reader.fieldnames or [])
    if not set(COUNTS[:2]) <= fields or ("session" not in fields and default_session is None):
        raise ValueError("History must contain swimmer_id, instructor_id and session")
    records = defaultdict(set)
    faults, sources = defaultdict(set), defaultdict(list)
    for number, row in numbered_rows(csv_text):
        if row.get("evidence") == "proposal" or row.get("status", "").strip().lower() == "active":
            continue
        sid, iid = row["swimmer_id"].strip(), row["instructor_id"].strip()
        session = (row.get("session") or default_session or "").strip()
        problems = _faults(row, session)
        raw = row.get("num_sessions", "").strip()
        kind = "reported" if "num_sessions" in fields else "enrollment"
        start = role = ""
        if fields.intersection(FIELDS[4:8]):
            kind = row.get("evidence", "").strip()
            if row.get("history_version") != "1" or kind not in {
                "actual", "scheduled", "missed", "enrollment", "reported"
            }:
                kind = "unknown"
            if kind in {"actual", "scheduled", "missed"}:
                start, role = row.get("slot_start", ""), row.get("role", "")
                try:
                    stamp = datetime.strptime(start, "%Y-%m-%dT%H:%M")
                    if (stamp.isoformat(timespec="minutes") != start
                            or role not in {"regular", "cover"} or (kind == "missed" and role != "regular")):
                        raise ValueError
                except ValueError:
                    kind = "unknown"
        if row.get("status", "archived").strip().lower() != "archived":
            kind = "unknown"
        if kind == "reported":
            if not raw.isascii() or not raw.isdigit() or len(raw) > 19 or not 0 < int(raw) < 2**63:
                problems.append("num_sessions not a positive whole number")
        else:
            raw = ""
        for problem in problems:
            faults[problem].add(number)
        if problems:
            continue
        cid = "" if kind == "reported" else row.get("class_id", "").strip()
        records[sid, iid, session].add((kind, start, role, cid, raw))
        if kind == "reported":
            sources[sid, iid, session].append(number)
    for key, events in records.items():
        if len({e[4] for e in events if e[0] == "reported"}) > 1:
            faults["conflicting counts for the same relationship and session"].update(sources[key])
    if faults:
        total = len(set().union(*faults.values()))
        raise ValueError(
            f"History has {total} invalid {'row' if total == 1 else 'rows'}. Nothing was used or saved. "
            + "; ".join(f"{reason}: {len(rows)} ({_row_list(rows)})" for reason, rows in faults.items())
            + ". Correct the source and select the file again.")
    return {key: sorted(events) for key, events in records.items()}


def _relationship(records):
    """Return the current run only. Absence of an event never implies a gap."""
    instructors = {iid for iid, _, _ in records}
    kinds = {event[0] for _, _, event in records}
    if kinds == {"reported"}:
        if len(instructors) != 1:
            return None, AMBIGUOUS
        return (next(iter(instructors)), min(term for _, term, _ in records),
                {"reported": sum(int(e[4]) for _, _, e in records)}), None
    if kinds & {"unknown", "reported", "enrollment"}:
        return None, AMBIGUOUS if len(instructors) > 1 else INSUFFICIENT
    timeline = {}
    for iid, term, (kind, start, role, _, _) in records:
        identity = (iid, term, role, kind == "missed")
        if timeline.setdefault(start, (identity, set()))[0] != identity:
            return None, AMBIGUOUS
        timeline[start][1].add(kind)
    current = None
    counts = defaultdict(int)
    missed = set()
    for (iid, term, role, gap), measures in (timeline[t] for t in sorted(timeline)):
        if gap:
            missed.add(term)
            if len(missed) >= 2:
                current = None
            continue
        if role == "cover":
            continue
        if current != iid:
            counts.clear()
        current, label = iid, term
        missed.clear()
        for measure in measures:
            counts[measure] += 1
    if current is None:
        return None, None
    return (current, label, dict(counts)), None


def reduce_database_history(csv_text, *, details=None, booked=None):
    groups = defaultdict(list)
    records_by_key = history_records(csv_text)
    # An unverified link never competes with counted lessons, in any term or with any instructor.
    # Links stay stored and listed for review. Without counted lessons they still ask for one.
    confirmed = {sid for (sid, _, _), events in records_by_key.items() if any(e[0] in COUNTED for e in events)}
    for (sid, iid, term), events in records_by_key.items():
        if booked is None or sid in booked:
            groups[sid].extend((iid, term, e) for e in events if not (sid in confirmed and e[0] == "enrollment"))
    rows, reviews = [], {}
    for sid, records in sorted(groups.items()):
        run, review = _relationship(records)
        if details is not None:
            details[sid] = {"familiar": sorted({iid for iid, _, e in records
                                                if e[0] in COUNTED})}
        if review:
            reviews[sid] = review
        if run:
            iid, term, counts = run
            if details is not None:
                details[sid].update(instructor_id=iid, counts=counts)
            measure = next(k for k in ("actual", "scheduled", "reported") if k in counts)
            rows.append(dict(swimmer_id=sid, instructor_id=iid, session=term, num_sessions=counts[measure]))
    return history_csv(rows, extended=False), reviews
