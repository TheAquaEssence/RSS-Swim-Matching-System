"""Turn an export's past classes into estimated teaching history for one run. Nothing here is saved to SQLite."""

import csv
import io
import re
from collections import defaultdict
from datetime import datetime, timedelta

from backend.history_reduction import MAX_LISTED_ROWS, history_records, records_csv

# The import writes this beside its converted inputs.
SAVED_NAME = "past_classes.csv"
_WEEKDAYS = {"M": 0, "Tu": 1, "W": 2, "Th": 3, "F": 4, "Sa": 5, "Su": 6}
_NOT_TAUGHT = re.compile(r"admin\w* error|no[\s-]*show", re.IGNORECASE)
_NOTES = {
    "unread": "Past classes could not be read. Do not treat as new",
    "term": "A past class has a term that is not clearly regular or summer, so it was left out",
    "instructor": "A past class has no confirmed instructor ID, so it was left out",
}


def _regular(session):
    """Return True for a regular term, False for summer and None if the label does not say."""
    label = session.casefold()
    if "summer" in label:
        return False
    if re.search(r"camp|break", label):
        return None
    return True if re.search(r"\d{4}", label) and re.search(r"fall|winter|spring", label) else None


def _day(value):
    try:
        return datetime.strptime(value.strip(), "%m/%d/%Y").date()
    except ValueError:
        return None


def _weekdays(text):
    """Read Jackrabbit's joined day codes, such as MTuWThF."""
    codes = re.findall("Tu|Th|Sa|Su|M|W|F", text)
    return {_WEEKDAYS[code] for code in codes} if codes and "".join(codes) == re.sub(r"[\s,]", "", text) else set()


def _lessons(start, end, weekdays):
    """Count scheduled class days, both ends included."""
    first = (start + timedelta(days=(day - start.weekday()) % 7) for day in weekdays)
    return sum((end - day).days // 7 + 1 for day in first if day <= end)


def _enrolled(row):
    """Return when the swimmer was in the class, or nothing if the dates are not reliable."""
    opened, closed = _day(row["class_start_date"]), _day(row["class_end_date"])
    starts = [day for day in (_day(row["enroll_date"]), opened) if day]
    ends = [day for day in (_day(row["drop_date"]), closed) if day]
    if not starts or not ends or (opened and closed and opened > closed):
        return None
    return max(starts), min(ends)


def _join(spans):
    """Merge overlapping enrollments in one class, so no lesson is counted twice."""
    joined: list[tuple] = []
    for start, end in sorted(spans):
        if joined and start <= joined[-1][1]:
            joined[-1] = joined[-1][0], max(end, joined[-1][1])
        else:
            joined.append((start, end))
    return joined


def merge_past_classes(history, past_csv):
    """Add estimates for every swimmer whose past classes were read.

    Returns the history CSV and a note for each reason something was left out.
    Dated classes replace that swimmer's undated archive links and any earlier estimate.
    """
    read, noted = set(), defaultdict(set)
    spans, undated = defaultdict(list), set()
    for row in csv.DictReader(io.StringIO(past_csv, newline="")):
        sid = row["swimmer_id"]
        if row["capture_status"] == "failed":
            noted["unread"].add(sid)
            continue
        read.add(sid)
        if row["capture_status"] == "blank" or _NOT_TAUGHT.search(row["drop_reason"]):
            continue
        term = " ".join(row["session"].split())
        regular = _regular(term)
        if not regular:
            if regular is None:
                noted["term"].add(sid)
            continue
        instructors = row["instructor_ids"].split()
        if not instructors:
            noted["instructor"].add(sid)
            continue
        enrolled, weekdays = _enrolled(row), _weekdays(row["days"])
        role = "regular" if len(instructors) == 1 else "shared"
        for iid in instructors:
            if enrolled and weekdays:
                if enrolled[0] <= enrolled[1]:
                    spans[sid, iid, term, role, row["class_id"], frozenset(weekdays)].append(enrolled)
            else:
                undated.add((sid, iid, term, role, row["class_id"]))

    records = defaultdict(set)
    for key, events in history_records(history).items():
        if kept := {e for e in events if key[0] not in read or e[0] not in ("enrollment", "estimated")}:
            records[key] = kept
    for sid, iid, term, role, cid in undated:
        records[sid, iid, term].add(("estimated", "", role, cid, ""))
    for (sid, iid, term, role, cid, weekdays), found in spans.items():
        for start, end in _join(found):
            if count := _lessons(start, end, weekdays):
                records[sid, iid, term].add(("estimated", f"{start}/{end}", role, cid, str(count)))

    notes = []
    for reason, text in _NOTES.items():
        if ids := sorted(noted[reason]):
            more = len(ids) - MAX_LISTED_ROWS
            notes.append(f"{text}: swimmer{'s' * (len(ids) > 1)} {', '.join(ids[:MAX_LISTED_ROWS])}"
                         + (f" and {more} more" if more > 0 else "") + ".")
    return records_csv(records), notes
