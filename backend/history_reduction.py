"""Validate counted relationships and reduce unordered teaching history."""

import csv
import io

from core.roster_scope import validate_csv_shape


class HistoryConflict(ValueError):
    """A stored count or origin needs operator review before import."""


def history_records(csv_text, *, default_session=None):
    """One count per relationship and session. Retain string entity IDs."""
    validate_csv_shape(io.StringIO(csv_text, newline=""), "History")
    reader = csv.DictReader(io.StringIO(csv_text, newline=""))
    fields = set(reader.fieldnames or [])
    if not {"swimmer_id", "instructor_id"} <= fields or (
        "session" not in fields and default_session is None
    ):
        raise ValueError("History must contain swimmer_id, instructor_id and session")
    records = {}
    for row in reader:
        sid, iid = row["swimmer_id"].strip(), row["instructor_id"].strip()
        session = (row.get("session") or default_session or "").strip()
        if not sid or not iid:
            raise ValueError("History contains missing entity IDs")
        if not all(value.isascii() and value.isdigit() for value in (sid, iid)):
            raise ValueError(
                "History swimmer_id and instructor_id must be numeric strings"
            )
        if not session:
            raise ValueError("History requires a session label for every row")
        raw = row.get("num_sessions", "1").strip()
        if (
            not raw.isascii()
            or not raw.isdigit()
            or len(raw) > 19
            or not 0 < int(raw) < 2**63
        ):
            raise ValueError("History num_sessions must be a positive integer")
        key = sid, iid, session
        count = int(raw)
        if records.setdefault(key, count) != count:
            raise ValueError(
                "History contains conflicting counts for the same relationship and session"
            )
    return records


def reduce_database_history(csv_text):
    groups = {}
    for (sid, iid, session), count in history_records(csv_text).items():
        groups.setdefault(sid, {})[iid, session] = count
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["swimmer_id", "instructor_id", "session", "num_sessions"])
    reviews = {}
    for sid, records in sorted(groups.items()):
        if len({iid for iid, _ in records}) > 1:
            reviews[sid] = (
                "Ambiguous teaching history: different instructors without reliable session order; continuity skipped"
            )
            continue
        # Use a stable representative label, never a chronological inference.
        iid, session = min(records)
        writer.writerow([sid, iid, session, sum(records.values())])
    return output.getvalue(), reviews
