"""Review the immutable staged roster. Only confirmed levels reach the worker."""
import csv
import re
from collections import Counter
from typing import Literal, TypedDict

from backend.csv_import import SWIMMERS_INTERNAL_HEADERS
from backend.services.assignment_choice import existing_assignments, keep_validator
from backend.services.slot_selection import check_selection, conflicts
from backend.services.weekly_matching import slot_folder
from backend.weekly_pilot import csv_text

Choice = Literal["keep", "reassign"]


class Evidence(TypedDict):
    status: Literal["current", "completed", "non-RSS", "failed"]
    level: int


class Decisions(TypedDict):
    default: Choice
    bookings: dict[str, Choice]
    levels: dict[str, list[Evidence]]


class Selection(TypedDict):
    slots: dict[str, Decisions]


class Confirmation(TypedDict):
    revision: str
    confirmed: bool


def current_level(records, booking=""):
    if not records:
        return "", "current RSS unconfirmed"
    if any(r["status"] == "failed" for r in records):
        return "", "RSS capture incomplete"
    active = {r["level"] for r in records if r["status"] == "current"}
    if len(active) > 1:
        return "", "multiple unfinished RSS levels"
    if not active:
        if any(r["status"] == "completed" for r in records):
            return "", "completed RSS only"
        return "", "non-RSS evidence"
    level = active.pop()
    if not 1 <= level <= 12:
        raise ValueError("Confirm an RSS level from 1 to 12.")
    # A class can contradict a supplied level, but cannot establish one.
    labels = {int(n) for n in re.findall(r"\b(?:RSS|Ready Set Swim)\s*(\d{1,2})\b", booking, re.I)}
    if labels and labels != {level}:
        return "", "current RSS conflicts with booking"
    return str(level), ""


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def describe_slots(root, slots):
    for slot in slots:
        if slot["status"] != "ready":
            continue
        slot["status"] = "unprocessed"
        slot["source_messages"] = slot["messages"]
        folder = slot_folder(root, slot)
        slot["levels"] = {s["swimmer_id"]: s["skill_level"] for s in rows(folder / "swimmers.csv")}
        classes = rows(folder / "classes.csv")
        slot["existing"] = existing_assignments(classes)
        slot["membership"] = {r["class_id"]: [sid for sid in (r["swimmer_1_id"], r["swimmer_2_id"]) if sid]
                              for r in classes}
        slot["overlaps"] = [other["index"] for other in slots if other != slot and
                            other["status"] not in ("unsupported", "blocked") and conflicts(slot, other)]


def preview_choices(classes, options, check):
    assignments = existing_assignments(classes)
    by_id = {row["class_id"]: row for row in classes}
    choices = {a["class_id"]: options["bookings"].get(a["class_id"], options["default"]) for a in assignments}
    if options["bookings"].keys() - choices.keys():
        raise ValueError("Review the current booking list.")
    counts = Counter(a["instructors"][0][0] for a in assignments
                     if choices[a["class_id"]] == "keep" and len(a["instructors"]) == 1)
    issues = {}
    for assignment in assignments:
        cid = assignment["class_id"]
        try:
            if len(assignment["instructors"]) != 1:
                raise ValueError("Multiple imported instructors. Choose Reassign or correct the source.")
            iid = assignment["instructors"][0][0]
            check(by_id[cid], iid)
            if choices[cid] == "keep" and counts[iid] > 1:
                raise ValueError("Competing Keep choices for one instructor. Release one booking.")
        except ValueError as exc:
            issues[cid] = str(exc)
    return choices, issues


def review_selection(root, slots, selection, references):
    selected = [i for i in range(len(slots)) if str(i) in selection]
    if len(selected) != len(selection):
        raise ValueError("Review the current slot list.")
    check_selection(slots, selected)
    totals = Counter(existing=0, eligible=0, locked=0, blocked=0)
    for i, slot in enumerate(slots):
        if i not in selected:
            if slot["status"] == "ready":
                slot["status"] = slot.pop("previous_status", "unprocessed")
            continue
        options = selection[str(i)]
        if options["levels"].keys() - slot["levels"].keys():
            raise ValueError("Review swimmer membership.")
        folder = slot_folder(root, slot)
        classes = rows(folder / "classes.csv")
        names = {sid: r["class_name"] for r in classes for sid in slot["membership"][r["class_id"]]}
        students = rows(folder / "swimmers.csv")
        slot["level_issues"] = {}
        for student in students:
            sid = student["swimmer_id"]
            changes = slot.get("corrections", {}).get(sid, {})
            student.update({k: v for k, v in changes.items() if k not in ("history", "skill_level")})
            records = options["levels"].get(sid, [])
            if "skill_level" in changes:
                records = [dict(status="current", level=int(changes["skill_level"]))]
            student["skill_level"], student["level_review"] = current_level(records, names[sid])
            if student["level_review"]:
                slot["level_issues"][sid] = student["level_review"]
        path = folder / "confirmed.csv"
        path.write_text(csv_text(students, [*SWIMMERS_INTERNAL_HEADERS, "level_review"]), encoding="utf-8", newline="")
        check = keep_validator(path, folder / "instructors.csv", references)
        choices, issues = preview_choices(classes, options, check)
        blocked = sum(choice == "keep" and cid in issues for cid, choice in choices.items())
        totals.update(existing=len(choices), eligible=len(choices) - len(issues),
                      locked=list(choices.values()).count("keep") - blocked, blocked=blocked)
        if slot["status"] != "ready":
            slot["previous_status"] = slot["status"]
        slot.update(choices=choices, conflicts=issues, status="ready", options=options)
    return dict(totals, selected=len(selected))
