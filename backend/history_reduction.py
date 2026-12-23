"""Reduce selected evidence without treating enrollment or file order as teaching."""

import csv
import io
from collections import defaultdict
from datetime import datetime

from core.roster_scope import validate_csv_shape

COUNTS = ["swimmer_id", "instructor_id", "session", "num_sessions"]
FIELDS = COUNTS + ["history_version", "evidence", "slot_start", "role", "class_id"]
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


def enrollment_rows(text):
    for row in csv.DictReader(io.StringIO(text)):
        sid, iid, term = (row[k].strip() for k in COUNTS[:3])
        if (term and sid.isascii() and sid.isdigit() and iid.isascii() and iid.isdigit()
                and row.get("status", "archived").strip().lower() == "archived"):
            yield dict(swimmer_id=sid, instructor_id=iid, session=term, history_version="1",
                       evidence="enrollment", class_id=row.get("class_id", "").strip())


def history_records(csv_text, *, default_session=None):
    """Group canonical events by the existing database relationship key."""
    validate_csv_shape(io.StringIO(csv_text, newline=""), "History")
    reader = csv.DictReader(io.StringIO(csv_text, newline=""))
    fields = set(reader.fieldnames or [])
    if not set(COUNTS[:2]) <= fields or ("session" not in fields and default_session is None):
        raise ValueError("History must contain swimmer_id, instructor_id and session")
    records = defaultdict(set)
    for row in reader:
        if row.get("evidence") == "proposal" or row.get("status", "").strip().lower() == "active":
            continue
        sid, iid = row["swimmer_id"].strip(), row["instructor_id"].strip()
        session = (row.get("session") or default_session or "").strip()
        if not sid or not iid:
            raise ValueError("History contains missing entity IDs")
        if not all(value.isascii() and value.isdigit() for value in (sid, iid)):
            raise ValueError("History swimmer_id and instructor_id must be numeric strings")
        if not session:
            raise ValueError("History requires a session label for every row")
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
                raise ValueError("History num_sessions must be a positive integer")
        else:
            raw = ""
        cid = "" if kind == "reported" else row.get("class_id", "").strip()
        records[sid, iid, session].add((kind, start, role, cid, raw))
    for events in records.values():
        if len({e[4] for e in events if e[0] == "reported"}) > 1:
            raise ValueError("History contains conflicting counts for the same relationship and session")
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
    for (sid, iid, term), events in history_records(csv_text).items():
        if booked is None or sid in booked:
            # A count confirmed for the same term replaces its enrollment link. The link stays stored.
            counted = any(e[0] in {"actual", "scheduled", "reported"} for e in events)
            groups[sid].extend((iid, term, e) for e in events if not (counted and e[0] == "enrollment"))
    rows, reviews = [], {}
    for sid, records in sorted(groups.items()):
        run, review = _relationship(records)
        if details is not None:
            details[sid] = {"familiar": sorted({iid for iid, _, e in records
                                                if e[0] in {"actual", "scheduled", "reported"}})}
        if review:
            reviews[sid] = review
        if run:
            iid, term, counts = run
            if details is not None:
                details[sid].update(instructor_id=iid, counts=counts)
            measure = next(k for k in ("actual", "scheduled", "reported") if k in counts)
            rows.append(dict(swimmer_id=sid, instructor_id=iid, session=term, num_sessions=counts[measure]))
    return history_csv(rows, extended=False), reviews
