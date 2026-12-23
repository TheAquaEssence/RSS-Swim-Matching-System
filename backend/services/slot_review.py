"""Review the immutable staged roster. Only confirmed levels reach the worker."""
import csv
from collections import Counter
from typing import Literal, TypedDict

from backend.services.assignment_choice import (
    existing_assignments, keep_validator, link_instructors, unavailable_conflicts,
)
from backend.services.slot_selection import check_selection, conflicts
from backend.services.swimmer_review import REVIEW_HEADERS, level_facts, review_students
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
        slot["rss"] = level_facts(review_students(rows(folder / "swimmers.csv"), classes))
        slot["existing"] = existing_assignments(classes)
        slot["linked_instructors"] = {r["class_id"]: ids for r in classes if (ids := link_instructors(r))}
        slot["membership"] = {r["class_id"]: [sid for sid in (r["swimmer_1_id"], r["swimmer_2_id"]) if sid]
                              for r in classes}
        slot["types"] = {r["class_id"]: r.get("booking_type", "unknown") for r in classes
                         if slot["membership"][r["class_id"]]}
        slot["overlaps"] = [other["index"] for other in slots if other != slot and
                            other["status"] not in ("unsupported", "blocked") and conflicts(slot, other)]


def preview_choices(classes, options, check, pool=()):
    assignments = existing_assignments(classes)
    by_id = {row["class_id"]: row for row in classes}
    choices = {a["class_id"]: options["bookings"].get(a["class_id"], options["default"]) for a in assignments}
    if options["bookings"].keys() - choices.keys():
        raise ValueError("Review the current booking list.")
    forced = unavailable_conflicts(classes, assignments, pool)
    choices.update(dict.fromkeys(forced, "reassign"))
    counts = Counter(a["instructors"][0][0] for a in assignments
                     if choices[a["class_id"]] == "keep" and len(a["instructors"]) == 1)
    issues = dict(forced)
    for assignment in assignments:
        cid = assignment["class_id"]
        if cid in forced:
            continue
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
        students = review_students(
            rows(folder / "swimmers.csv"), classes, slot.get("corrections"), options["levels"])
        slot["level_issues"] = {s["swimmer_id"]: s["level_review"] for s in students if s["level_review"]}
        slot["rss"] = level_facts(students)
        path = folder / "confirmed.csv"
        path.write_text(csv_text(students, REVIEW_HEADERS), encoding="utf-8", newline="")
        check = keep_validator(path, folder / "instructors.csv", references)
        pool = {row["instructor_id"] for row in rows(folder / "instructors.csv")}
        choices, issues = preview_choices(classes, options, check, pool)
        blocked = sum(choice == "keep" and cid in issues for cid, choice in choices.items())
        totals.update(existing=len(choices), eligible=len(choices) - len(issues),
                      locked=list(choices.values()).count("keep") - blocked, blocked=blocked)
        if slot["status"] != "ready":
            slot["previous_status"] = slot["status"]
        slot.update(choices=choices, conflicts=issues, status="ready", options=options)
    return dict(totals, selected=len(selected))
