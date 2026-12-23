"""Decide which exported classes can enter matching, and with which times.

Source values stay beside the values used. Nothing here moves a booking,
invents a member or drops a class without counting it.
"""

import csv
import io
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime

from backend.csv_import import import_classes
from backend.jackrabbit_bundle import CLASSES_FILE, PAIRINGS_FILE, STUDENTS_FILE
from backend.jackrabbit_roster import names_class, suggest_members
from core.program import program_issue
from core.roster_scope import DAYS, parse_days

LESSON = 30
NEARBY = 120


def clock(value):
    """Minutes from a source time, or nothing if it cannot be read."""
    for pattern in ("%H:%M", "%I:%M %p"):
        try:
            parsed = datetime.strptime(str(value or "").strip().upper(), pattern)
            return parsed.hour * 60 + parsed.minute
        except ValueError:
            pass
    return None


def show(minute):
    return "" if minute is None else f"{minute // 60:02}:{minute % 60:02}"


@dataclass
class Schedule:
    """Applied times, or the question staff must answer first."""

    days: tuple
    start: int | None
    source: dict
    problem: str = ""
    reason: str = ""
    confirm_uniform: bool = False
    confirmed_uniform: bool = False

    @property
    def end(self):
        return None if self.start is None else self.start + LESSON

    def describe(self):
        return dict(
            source=self.source, problem=self.problem, reason=self.reason,
            confirm_uniform=self.confirm_uniform, confirmed_uniform=self.confirmed_uniform,
            applied=dict(days=list(self.days), start=show(self.start), end=show(self.end)),
        )


@dataclass
class Scope:
    rows: list
    links: list
    schedules: dict
    held: dict
    suggestions: dict
    placed: set
    counts: Counter
    warnings: list = field(default_factory=list)
    program_issues: dict = field(default_factory=dict)

    def summary(self):
        """Counts only. These records need no acknowledgement."""
        labels = dict(
            other_classes="active links to classes outside this selection, excluded",
            ended="ended enrollment links, excluded",
            archived="archived links, kept apart from current membership",
            inactive="classes not marked active, excluded",
            empty_zero="empty classes of size zero, excluded",
            empty="classes with no active swimmers",
            invalid_ids="links with a missing or invalid ID. Correct them at the source",
            duplicates="repeated active links, counted once",
        )
        return [dict(code=code, count=self.counts[code], text=text)
                for code, text in labels.items() if self.counts[code]]


def _source_schedule(row, evidence):
    """Read the listed values and say whether the source itself verified them."""
    days, start, end = parse_days(row["Days"]), clock(row["Start Time"]), clock(row["End Time"])
    source = dict(days=row["Days"].strip(), start=row["Start Time"].strip(), end=row["End Time"].strip())
    verified = {"days": bool(days), "start": start is not None, "end": end is not None}
    uniform = len(days) == 1
    if evidence:
        listed = evidence.schedule
        days = tuple(day for day in DAYS if day in (listed.days.value or []))
        start, end = clock(listed.start_time.value), clock(listed.end_time.value)
        verified = {
            "days": bool(days) and listed.days.status == "captured",
            "start": start is not None and listed.start_time.status == "captured",
            "end": end is not None and listed.end_time.status == "captured",
        }
        uniform = listed.same_time_each_day is True or (len(days) == 1 and listed.same_time_each_day is None)
        varies = listed.same_time_each_day is False
        source = dict(
            days=listed.days.original or ", ".join(days),
            start=listed.start_time.original or show(start),
            end=listed.end_time.original or show(end),
        )
    else:
        varies = False
    return days, start, end, verified, uniform, varies, source


def _resolve(raw, override, nearby):
    days, start, end, verified, uniform, varies, source = raw
    if override:
        chosen = tuple(day for day in DAYS if day in override["days"])
        minute = clock(override["start"])
        if start is not None and chosen == days and minute == start and end == start + LESSON:
            return Schedule(chosen, minute, source)
        return Schedule(chosen, minute, source, reason="Staff set this time locally.")

    def ask(problem):
        return Schedule(days, start, source, problem=problem)

    if not days or not verified["days"]:
        return ask("Confirm the weekday. The source does not verify it.")
    if start is None or not verified["start"]:
        return ask("Confirm the start time. The source does not verify it.")
    if varies:
        return ask("The time varies between weekdays. Confirm one shared time or correct the source.")
    if not uniform:
        return Schedule(days, start, source, problem="Confirm that the listed time applies to every listed weekday.",
                        confirm_uniform=len(days) > 1)
    if verified["end"] and end - start == LESSON:
        return Schedule(days, start, source)
    if any(shared & set(days) and (start - other) % LESSON == 0 and abs(start - other) <= NEARBY
           for shared, other in nearby):
        length = f"{end - start} minutes" if verified["end"] and end > start else "no verified end time"
        return Schedule(days, start, source,
                        reason=f"The source lists {length}. The app assumed a 30-minute lesson.")
    return ask("Confirm the time. It is not 30 minutes and no nearby class supports the start.")


def scope_bookings(bundle, adjustments=None):
    """Apply explicit staff confirmations before grouping any slot."""
    adjustments = adjustments or {}
    times, placements = adjustments.get("times", {}), adjustments.get("placements", {})
    stage = bundle.staging
    evidence = {c.class_id: c for c in stage.evidence.classes} if stage else {}

    def table(name):
        return list(csv.DictReader(io.StringIO(bundle.files[name], newline="")))

    raw = [*table(CLASSES_FILE), *(stage.pending if stage else [])]
    held = dict(stage.held) if stage else {}
    counts = Counter()
    listed, inactive = {}, set()
    for row in raw:
        cid = row["Class ID"].strip()
        if row["Status"].strip().lower() != "active":
            inactive.add(cid)
            held.pop(cid, None)
        elif cid.isascii() and cid.isdigit():
            listed.setdefault(cid, []).append(row)
        else:
            raise ValueError("A numeric Class ID is required for every active class.")
    counts["inactive"] = len(inactive - listed.keys())
    if set(times) - listed.keys() or set(placements) - listed.keys():
        raise ValueError("Review the current booking list.")
    uniform_ids = set(adjustments.get("uniform", []))
    if uniform_ids - listed.keys() or uniform_ids & times.keys():
        raise ValueError("Review the current weekday confirmations.")
    confirmed = set(adjustments.get("lessons", ()))
    issues = {}
    sources = {}
    for cid, rows in listed.items():
        programs = {program_issue(row["Cat 1"], row["Class"], row["Size"], confirmed=cid in confirmed)
                    for row in rows}
        if len(programs) != 1:
            raise ValueError("Conflicting program information for one class.")
        if issue := programs.pop():
            issues[cid] = issue
        options = [_source_schedule(row, evidence.get(cid)) for row in rows]
        if any(option[:-1] != options[0][:-1] for option in options):
            raise ValueError("Conflicting registration periods or times for one class.")
        option = options[0]
        if cid in uniform_ids:
            days, start, end, ok, uniform, varies, source = option
            if uniform or varies or len(days) < 2 or not ok["days"] or not ok["start"]:
                raise ValueError("Confirm only listed recurring starts with unknown weekday consistency.")
            option = (days, start, end, ok, True, False, source)
        sources[cid] = option
    nearby = {cid: (set(days), start, listed[cid][0]["Session"].strip())
              for cid, (days, start, end, ok, uniform, _, _) in sources.items()
              if cid not in issues and cid not in times and uniform and all(ok.values()) and end - start == LESSON}
    # Only independent evidence supports an adjustment. Never chain inferred ends.
    for cid, override in times.items():
        if cid in issues:
            continue
        nearby[cid] = (set(override["days"]), clock(override["start"]), listed[cid][0]["Session"].strip())
    schedules = {}
    for cid, option in sources.items():
        term = listed[cid][0]["Session"].strip()
        others = [(days, start) for other, (days, start, label) in nearby.items() if other != cid and label == term]
        schedules[cid] = _resolve(option, times.get(cid), others)
        schedules[cid].confirmed_uniform = cid in uniform_ids

    every_link = stage.links if stage else table(PAIRINGS_FILE)
    links, seen, astray = [], set(), []
    linked = Counter()
    for link in every_link:
        cid, sid = link["class_id"].strip(), link["swimmer_id"].strip()
        status = link["status"].strip().lower()
        if status == "archived":
            counts["archived"] += 1
        elif not cid.isascii() or not cid.isdigit():
            counts["invalid_ids"] += 1
            if status == "active":
                astray.append((sid, link["class_name"]))
        elif cid not in listed:
            counts["other_classes" if status == "active" else "ended"] += 1
        else:
            if status == "active":
                if not sid.isascii() or not sid.isdigit():
                    counts["invalid_ids"] += 1
                elif (cid, sid) in seen:
                    counts["duplicates"] += 1
                else:
                    seen.add((cid, sid))
                    linked[cid] += 1
            links.append(link)

    students = [row for row in table(STUDENTS_FILE) if row["Status"].strip().lower() == "active"]
    suggestions = suggest_members(
        {cid: rows[0]["Class"] for cid, rows in listed.items()}, seen, students,
    )
    current = {row["Student ID"].strip(): row["Current Classes"] for row in students}
    for sid, label in astray:
        # A link without its class ID could be the missing half of a pair.
        for cid, rows in listed.items():
            name = rows[0]["Class"]
            if names_class(label, name) or names_class(current.get(sid, ""), name):
                held.setdefault(cid, "an active link for this class name has no valid class ID")
                suggestions[cid] = sorted({*suggestions.get(cid, []), *([sid] if sid.isdigit() else [])})
    placed = set()
    for cid in listed:
        if cid in held or linked[cid]:
            continue
        verified_empty = cid in evidence and evidence[cid].roster.status == "empty"
        if not verified_empty and suggestions.get(cid):
            held[cid] = "no active enrollment link, but a swimmer lists this class"
        elif listed[cid][0]["Size"].strip() == "0" or (cid in evidence and evidence[cid].size.value == 0):
            counts["empty_zero"] += 1
            del schedules[cid]
        else:
            counts["empty"] += 1
    for cid, chosen in placements.items():
        known = {sid for other, sid in seen if other == cid}
        allowed = known | set(suggestions.get(cid, []))
        if cid not in held or not 1 <= len(chosen) <= 2 or len(set(chosen)) != len(chosen) or not (
            known <= set(chosen) <= allowed
        ):
            raise ValueError("Confirm one or two suggested swimmers, including every linked swimmer.")
        links = [link for link in links if link["class_id"].strip() != cid]
        blank = dict.fromkeys(every_link[0] if every_link else (), "")
        links.extend({**blank, "class_id": cid, "swimmer_id": sid, "status": "active"} for sid in chosen)
        del held[cid]
        placed.add(cid)

    rows = []
    for cid, schedule in schedules.items():
        for row in listed[cid]:
            row = dict(row)
            if schedule.start is not None:
                row.update({"Start Time": show(schedule.start), "End Time": show(schedule.end)})
            if schedule.days:
                row["Days"] = ", ".join(schedule.days)
            rows.append(row)
    return Scope(rows, links, schedules, {c: r for c, r in held.items() if c in schedules}, suggestions,
                 placed, counts, program_issues=issues)


def converted_rows(scope, fields, verified_sizes):
    """Reuse the normal class conversion, one class at a time, for complete times only."""
    text = io.StringIO(newline="")
    writer = csv.DictWriter(text, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    for row in scope.rows:
        writer.writerow({**row, "Start Time": row["Start Time"] or "?", "End Time": row["End Time"] or "?"})
    converted, warnings = import_classes(text.getvalue(), verified_sizes=verified_sizes, review_programs=True)
    return list(csv.DictReader(io.StringIO(converted, newline=""))), warnings
