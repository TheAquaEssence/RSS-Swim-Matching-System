"""Reduce selected evidence without treating enrollment or file order as teaching."""

import csv
import io
import re
from collections import defaultdict
from datetime import date, datetime

from core.roster_scope import validate_csv_shape

COUNTS = ["swimmer_id", "instructor_id", "session", "num_sessions"]
FIELDS = COUNTS + ["history_version", "evidence", "slot_start", "role", "class_id"]
# Preferred first. An estimate comes from the scheduled days of a dated past class.
MEASURES = ("actual", "scheduled", "reported", "estimated")
COUNTED = frozenset(MEASURES)
MAX_LISTED_ROWS = 20
AMBIGUOUS = "Ambiguous teaching history: unreliable instructor order, continuity skipped"
SHARED = "Past class with several instructors: none gets credit until staff confirm who taught it"
UNDATED = "Past teaching without reliable dates: that instructor is not protected"
INSUFFICIENT = "Insufficient teaching history: no comparable lesson evidence, continuity skipped"


class HistoryConflict(ValueError):
    """A stored count or origin needs operator review before import."""


def history_csv(rows, *, extended=True):
    output = io.StringIO()
    writer = csv.DictWriter(output, FIELDS if extended else COUNTS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


def records_csv(records):
    """Write grouped events back to the format ``history_records`` reads."""
    return history_csv(
        dict(swimmer_id=sid, instructor_id=iid, session=term, num_sessions=count, history_version="1",
             evidence=kind, slot_start=start, role=role, class_id=cid)
        for (sid, iid, term), events in sorted(records.items()) for kind, start, role, cid, count in sorted(events))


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


def _estimate_valid(start, role, count):
    """An estimate names the first and last day it covers, or neither if the source has no reliable dates."""
    if role not in {"regular", "shared"}:
        return False
    if not start and not count:
        return True
    try:
        first, last = map(date.fromisoformat, start.split("/"))
    except ValueError:
        return False
    return start == f"{first}/{last}" and first <= last and bool(re.fullmatch("[1-9][0-9]{0,5}", count))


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
                "actual", "scheduled", "missed", "enrollment", "reported", "estimated"
            }:
                kind = "unknown"
            if kind == "estimated":
                start, role = row.get("slot_start", ""), row.get("role", "")
                if not _estimate_valid(start, role, raw):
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
        elif kind != "estimated":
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


def _year_after(day):
    try:
        return day.replace(year=day.year + 1)
    except ValueError:  # 29 February
        return day.replace(year=day.year + 1, day=28)


def _total(units):
    """Add the lessons of several terms. Terms counted in different ways share only an estimate."""
    if len({frozenset(term & {"reported", "estimated"}) for term in map(dict.keys, units)}) == 1:
        totals: dict[str, int] = defaultdict(int)
        for term in units:
            for unit, count in term.items():
                totals[unit] += count
        return dict(totals)
    best = ("reported", "actual", "scheduled", "estimated")
    return {"estimated": sum(next((term[unit] for unit in best if unit in term), 0) for term in units)}


def _relationship(records, first_lesson):
    """Return the protected run, every backup instructor and the reasons staff should look.

    The most recent dated regular class names the protected instructor. A confirmed
    count replaces the estimate for the same instructor and term.
    """
    grouped = defaultdict(list)
    for iid, term, event in records:
        grouped[iid, term].append(event)
    classes, reported, shared = [], {}, defaultdict(set)
    counted, last, undated = set(), {}, False
    for key, events in grouped.items():
        kinds = {e[0] for e in events if e[2] != "cover"}
        lessons = kinds & {"actual", "scheduled"}
        confirmed = lessons or "reported" in kinds
        if confirmed:
            counted.add(key)
        dated = False
        for kind, start, role, cid, count in events:
            if kind == "reported":
                reported[key] = int(count)
            elif kind == "unknown":
                undated = True
            elif kind == "estimated":
                if role == "shared":
                    shared[key[1], cid, start].add(key)
                    if not confirmed:
                        continue
                if not start:
                    undated = True
                    continue
                first, end = map(date.fromisoformat, start.split("/"))
                classes.append((end, first, key, {} if confirmed else {"estimated": int(count)}))
                counted.add(key)
                dated = True
            elif kind in lessons and role == "regular":
                day = datetime.fromisoformat(start).date()
                classes.append((day, day, key, {} if key in reported else {kind: 1}))
                dated = True
        undated |= bool(confirmed) and not dated
    classes.sort(key=lambda item: item[:3], reverse=True)

    def lessons_in(items, keys):
        found = {key: defaultdict(int) for key in keys}
        for _, _, key, units in items:
            if key in found and key not in reported:
                for unit, count in units.items():
                    found[key][unit] += count
        return _total([{"reported": reported[key]} if key in reported else units for key, units in found.items()])

    ended = classes[0][0] if classes else None
    for end, _, (iid, _), _ in classes:
        last.setdefault(iid, end.isoformat())
    backups = {iid: {"counts": lessons_in(classes, {key for key in counted if key[0] == iid}), "last": last.get(iid, "")}
               for iid in sorted({key[0] for key in counted})}
    # An older shared class cannot change who taught last. It stays listed with the swimmer's history.
    unsettled = [start for (_, _, start), keys in shared.items() if not keys & counted]
    reviews = [SHARED] if any(not ended or not start or start.split("/")[1] >= ended.isoformat()
                              for start in unsettled) else []
    if undated:
        reviews.append(UNDATED)
    if not ended:
        if len(backups) > 1:
            return None, backups, [AMBIGUOUS]
        if any(e[0] == "enrollment" for _, _, e in records):
            reviews = [AMBIGUOUS if len({iid for iid, _, _ in records}) > 1 else INSUFFICIENT]
        return None, backups, reviews
    if len({key[0] for end, _, key, _ in classes if end == ended}) > 1:
        return None, backups, [AMBIGUOUS, *reviews]
    if first_lesson and first_lesson > _year_after(ended):
        return None, backups, reviews
    current = classes[0][2][0]
    run = [classes[0]]
    began = classes[0][1]
    for item in classes[1:]:
        end, first, key, _ = item
        if key[0] != current:
            continue
        # Another instructor's class only ends the run when it falls between these two.
        replaced = any(other[0] != current and first < start < run[-1][1] and end < stop < run[-1][0]
                       for stop, start, other, _ in classes)
        if replaced or began > _year_after(end):
            break
        run.append(item)
        began = min(began, first)
    del backups[current]
    return (current, run[0][2][1], lessons_in(run, {item[2] for item in run})), backups, reviews


def reduce_database_history(csv_text, *, details=None, booked=None, starts=None):
    """``starts`` maps each swimmer to the first lesson of the booking being filled."""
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
        run, backups, found = _relationship(records, (starts or {}).get(sid))
        if details is not None:
            details[sid] = {"familiar": sorted({iid for iid, _, e in records
                                                if e[0] in COUNTED and e[2] != "shared"})}
            if backups:
                details[sid]["backups"] = backups
        if found:
            reviews[sid] = ". ".join(found)
        if run:
            iid, term, counts = run
            if details is not None:
                details[sid].update(instructor_id=iid, counts=counts)
            measure = next(k for k in MEASURES if k in counts)
            rows.append(dict(swimmer_id=sid, instructor_id=iid, session=term, num_sessions=counts[measure]))
    return history_csv(rows, extended=False), reviews
