"""Partition a Jackrabbit week into independent fixed rosters and dated pools."""

import csv
import io
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from backend.csv_import import import_classes
from backend.jackrabbit_bundle import CLASSES_FILE, FILE_HEADERS, PAIRINGS_FILE
from backend.jackrabbit_roster import build_fixed_roster
from core.roster_scope import DAYS as DAYS, slot_key



def csv_text(rows, fields):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def minutes(value):
    if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value):
        raise ValueError("Use 24-hour HH:MM times")
    return int(value[:2]) * 60 + int(value[3:])


def availability(text, monday):
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff"), newline=""), strict=True)
    if reader.fieldnames != ["instructor_id", "date", "start_time", "end_time"]:
        raise ValueError("Expected instructor_id,date,start_time,end_time")
    ranges = defaultdict(list)
    for number, row in enumerate(reader, 2):
        try:
            iid = row["instructor_id"].strip()
            day = date.fromisoformat(row["date"])
            start, end = minutes(row["start_time"]), minutes(row["end_time"])
            if (None in row or not iid.isascii() or not iid.isdigit() or start >= end
                    or day.isoformat() != row["date"] or not 0 <= (day - monday).days < 7):
                raise ValueError
        except (AttributeError, TypeError, ValueError) as exc:
            raise ValueError(f"Check availability row {number} and the selected week") from exc
        ranges[day].append((iid, start, end))
    return ranges


@dataclass(frozen=True)
class PilotSlot:
    day: date
    start: int
    rows: list[dict]
    links: list[dict]
    pool: set[str]
    overlap: bool
    held: dict[str, str] | None = None

    def roster(self):
        return build_fixed_roster(
            csv_text(self.rows, self.rows[0].keys()),
            csv_text(self.links, FILE_HEADERS[PAIRINGS_FILE]),
            held=self.held,
        )


def weekly_slots(bundle, monday, ranges):
    if monday.weekday() != 0:
        raise ValueError("Choose the Monday of the pilot week")
    converted, warnings = import_classes(bundle.files[CLASSES_FILE])
    classes = csv.DictReader(io.StringIO(converted, newline=""))
    slots = defaultdict(list)
    seen = {}
    outside = set()
    for row in classes:
        if bundle.staging and (not row["start_date"] or not row["end_date"]):
            warnings.append(f"Class {row['class_id']} held for review — verify dates.")
            seen[row["class_id"]] = None
            continue
        weekday, start, end = slot_key(row)
        if weekday not in DAYS:
            raise ValueError("Use detected slots for a class that repeats on several weekdays")
        day = monday + timedelta(days=DAYS.index(weekday))
        first, last = date.fromisoformat(row["start_date"]), date.fromisoformat(row["end_date"])
        cid = row["class_id"]
        key = (day, start, end)
        bounds = (key, first, last)
        if first > last or seen.setdefault(cid, bounds) != bounds:
            raise ValueError("Conflicting class dates or slots. Verify the export.")
        if first <= day <= last:
            slots[key].append(row)
        else:
            outside.add(cid)
    if not slots:
        raise ValueError("No active classes in the selected week")
    locations = {row["location"].strip().casefold() for rows in slots.values() for row in rows}
    if len(locations) != 1:
        raise ValueError("Choose one location for this availability file")
    if outside:
        warnings.append(f"{len(outside)} active classes outside the selected week.")
    links = csv.DictReader(io.StringIO(bundle.files[PAIRINGS_FILE], newline=""))
    members = defaultdict(list)
    unlisted = 0
    for link in links:
        status = link["status"].strip().lower()
        if status == "archived":
            continue
        cid = link["class_id"].strip()
        if cid in seen:
            members[cid].append(link)
        else:
            unlisted += 1
    if unlisted:
        warnings.append(f"{unlisted} enrollment links outside the exported classes. Excluded.")

    planned = []
    for day, start, end in sorted(slots):
        rows = slots[day, start, end]
        ids = dict.fromkeys(row["class_id"] for row in rows)
        active = [link for cid in ids for link in members[cid]]
        pool = {iid for iid, a, b in ranges.get(day, []) if a <= start and b >= end}
        overlap = any(d == day and s != start and start < e and s < end for d, s, e in slots)
        held = {cid: bundle.staging.held[cid] for cid in ids if bundle.staging and cid in bundle.staging.held}
        planned.append(PilotSlot(day, start, rows, active, pool, overlap, held))
    return planned, warnings
