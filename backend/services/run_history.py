"""Teaching history for one run: what it covers, and staff corrections that stay local until saved."""

import csv
import io
from typing import Literal, NotRequired, TypedDict

from backend.history_reduction import enrollment_rows, history_csv, history_records, records_csv
from backend.history_update import LESSONS, describe


class Edit(TypedDict):
    swimmer_id: str
    instructor_id: str
    session: str
    action: Literal["count", "exclude", "reset"]
    count: NotRequired[str]


def _numeric(value):
    return value.isascii() and value.isdigit()


def merge_edits(existing, changes, swimmers=None):
    """Keep at most one edit for each swimmer, instructor and term."""
    merged = {(e["swimmer_id"], e["instructor_id"], e["session"]): e for e in existing}
    for change in changes:
        key = tuple(change[k].strip() for k in ("swimmer_id", "instructor_id", "session"))
        if not all(key) or not _numeric(key[0]) or not _numeric(key[1]) or len(key[2]) > 200 or "\x00" in key[2]:
            raise ValueError("Enter the swimmer ID, instructor ID and term.")
        if swimmers is not None and key[0] not in swimmers:
            raise ValueError("Choose a swimmer in the current roster.")
        if change["action"] == "reset":
            merged.pop(key, None)
            continue
        count = change.get("count", "").strip()
        if change["action"] == "count" and (not _numeric(count) or not 0 < len(count) < 7 or not int(count)):
            raise ValueError("Enter a positive whole number of lessons.")
        merged[key] = dict(zip(("swimmer_id", "instructor_id", "session"), key, strict=True),
                           action=change["action"], count=str(int(count)) if change["action"] == "count" else "")
    return list(merged.values())


def apply_edits(text, edits):
    """Replace a measure with the staff-reported count, keeping links and past-class dates as separate evidence."""
    if not edits:
        return text
    records = history_records(text)
    for edit in edits:
        key = (edit["swimmer_id"], edit["instructor_id"], edit["session"])
        events = records.pop(key, [])
        if edit["action"] == "count":
            links = [e for e in events if e[0] in ("enrollment", "estimated")]
            records[key] = sorted([*links, ("reported", "", "", "", edit["count"])])
    return records_csv(records)


def relationships(text, swimmers, edits=(), links_text=""):
    """List each previous relationship of the booked swimmers, including archive links with no count."""
    found = {key: list(events) for key, events in history_records(text).items() if key[0] in swimmers}
    if links_text:
        for row in enrollment_rows(links_text):
            key = (row["swimmer_id"], row["instructor_id"], row["session"])
            if key[0] in swimmers:
                found.setdefault(key, []).append(("enrollment", "", "", row["class_id"], ""))
    changes = {(e["swimmer_id"], e["instructor_id"], e["session"]): e for e in edits if e["swimmer_id"] in swimmers}
    result = []
    for key in sorted(found.keys() | changes.keys()):
        events, change = found.get(key, []), changes.get(key)
        kinds = {event[0] for event in events}
        text = describe(events)
        measured = kinds & (LESSONS | {"reported"}) or "estimated" in text
        result.append(dict(
            swimmer_id=key[0], instructor_id=key[1], session=key[2],
            evidence=text or ("confirmed missed term" if "missed" in kinds else
                                          "past class with several instructors" if any(e[2] == "shared" for e in events) else
                                          "past class without reliable dates" if "estimated" in kinds else
                                          "archive link only" if "enrollment" in kinds else
                                          "unverified evidence" if kinds else "added by staff"),
            state="counted" if measured else "link" if "enrollment" in kinds else "other",
            linked="enrollment" in kinds, action=change["action"] if change else "",
            count=change["count"] if change else ""))
    return result


def corrections(edits, slots):
    """Collect only what staff typed about past teaching. Assignments are never included."""
    chosen = {(e["swimmer_id"], e["instructor_id"], e["session"]): e["count"] for e in edits if e["action"] == "count"}
    for slot in slots:
        for sid, fields in slot.get("corrections", {}).items():
            if "history" not in fields:
                continue
            chosen = {key: count for key, count in chosen.items() if key[0] != sid}
            parts = [part.strip() for part in fields["history"].split(",")]
            if len(parts) == 3:
                chosen[sid, parts[0], parts[1]] = parts[2]
    return history_csv([dict(swimmer_id=s, instructor_id=i, session=t, num_sessions=c)
                        for (s, i, t), c in sorted(chosen.items())], extended=False)


def select_rows(text, keys):
    rows = [r for r in csv.DictReader(io.StringIO(text)) if [r["swimmer_id"], r["instructor_id"], r["session"]] in keys]
    if not rows or len(rows) != len(keys):
        raise ValueError("Choose corrections shown in this summary.")
    return history_csv(rows, extended=False)


def coverage(source, sessions, rows, swimmers, slots):
    """Say what this run can use, and why when it can use nothing."""
    used = {r["swimmer_id"] for r in rows if (r["state"] == "counted" or r["action"] == "count") and r["action"] != "exclude"}
    links = sum(r["state"] == "link" and not r["action"] for r in rows)
    message = ""
    if not used:
        reason = {"none": "No history was chosen.", "csv": "The history CSV has no counted lessons for these swimmers.",
                  "database": "Saved history has no counted lessons for these swimmers." if sessions
                  else "Saved history is empty."}[source]
        message = reason + " Continuity matching is unavailable. Valid Keep choices still apply."
    return dict(source=source, terms=[s.get("label", str(s["id"])) for s in sessions], slots=slots,
                swimmers=len(swimmers), covered=len(used), links=links, message=message)
