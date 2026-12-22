"""Detect recurring slots without inventing an occurrence or a shift schedule."""
import csv
import io
from collections import defaultdict
from datetime import date, timedelta

from backend.csv_import import import_classes
from backend.jackrabbit_bundle import CLASSES_FILE, PAIRINGS_FILE
from backend.weekly_pilot import DAYS, PilotSlot
from core.roster_scope import slot_key


def enrollment_groups(links):
    """Retain active membership even when a slot cannot enter matching."""
    groups = defaultdict(dict)
    for link in links:
        sid = link["swimmer_id"].strip()
        groups[link["class_id"].strip()][sid if sid.isascii() and sid.isdigit() else "Unknown"] = None
    return {cid: list(ids) for cid, ids in groups.items()}


def detect_slots(bundle, pool):
    converted, warnings = import_classes(bundle.files[CLASSES_FILE])
    grouped = defaultdict(list)
    seen = {}
    for row in csv.DictReader(io.StringIO(converted, newline="")):
        cid = row["class_id"]
        problem = ""
        try:
            weekday, start, _ = slot_key(row)
        except ValueError as exc:
            weekday, start, problem = row["day_of_week"], -1, str(exc)
        first, last, term = row["start_date"], row["end_date"], row["session"]
        if not problem:
            try:
                day = date.fromisoformat(first)
                day += timedelta(days=(DAYS.index(weekday) - day.weekday()) % 7)
                if not term or day > date.fromisoformat(last):
                    raise ValueError
                first = day.isoformat()
            except (ValueError, OverflowError):
                problem = "Verify the registration period and applicable dates."
        if row["cat_1"].casefold() not in ("rss", "ready set swim", "ready, set, swim!"):
            problem = "Unsupported or unknown program. Verify the RSS category."
        key = (first, weekday, start, last, term, problem, cid if problem else "")
        if seen.setdefault(cid, key) != key:
            raise ValueError("Conflicting registration periods or times for one class.")
        grouped[key].append(row)
    if not grouped:
        raise ValueError("No active classes found.")
    members = defaultdict(list)
    for link in csv.DictReader(io.StringIO(bundle.files[PAIRINGS_FILE], newline="")):
        status = link["status"].strip().lower()
        if status == "archived":
            continue
        cid = link["class_id"].strip()
        if status != "active" or cid not in seen:
            raise ValueError("Verify active enrollment links against the exported classes.")
        members[cid].append(link)
    for index, (key, rows) in enumerate(sorted(grouped.items())):
        first, weekday, start, last, term, problem, _ = key
        ids = dict.fromkeys(row["class_id"] for row in rows)
        links = [link for cid in ids for link in members[cid]]
        meta = dict(index=index, weekday=weekday, term=term, through=last,
                    date=first, start=rows[0]["start_time"], end=rows[0]["end_time"])
        if problem:
            meta["blocked_members"] = enrollment_groups(links)
            meta.update(status="unsupported" if problem.startswith("Unsupported") else "blocked",
                        classes=len(ids), bookings=len({r["class_id"] for r in links}),
                        enrolled=len({r["swimmer_id"] for r in links}), available=len(pool),
                        messages=[problem], exported=False, assigned_groups=0)
            yield None, meta, warnings
        else:
            meta.update(start=f"{start//60:02}:{start%60:02}", end=f"{(start+30)//60:02}:{(start+30)%60:02}")
            held = {cid: bundle.staging.held[cid] for cid in ids if bundle.staging and cid in bundle.staging.held}
            yield PilotSlot(date.fromisoformat(first), start, rows, links, pool, False, held), meta, warnings


def conflicts(a, b):
    return (a["weekday"] == b["weekday"] and a["start"] < b["end"] and b["start"] < a["end"]
            and max(a["date"], b["date"]) <= min(a["through"], b["through"]))


def check_selection(slots, selected):
    if not selected or any(type(i) is not int or not 0 <= i < len(slots) or
                           slots[i]["status"] in ("unsupported", "blocked") for i in selected):
        raise ValueError("Select supported slots with verified registration periods.")
    retained = {i for i, slot in enumerate(slots) if slot["exported"]}
    for i in selected:
        for j in retained.union(selected) - {i}:
            if conflicts(slots[i], slots[j]):
                raise ValueError(f"Slots {i+1} and {j+1} overlap. Check selected and retained results.")
