"""Convert enrollment links into immutable groups, separately from history."""

import csv
import io
import json
import re
from collections import Counter
from dataclasses import dataclass

from core.roster_scope import validate_single_slot


# Known endings from the source. Any other status needs a person to read it.
ENDED = frozenset({"inactive", "dropped", "withdrawn", "transferred", "completed", "cancelled", "canceled", "ended"})
BOOKING_TYPES = {"1": "private", "2": "semi-private"}


@dataclass(frozen=True)
class RosterImport:
    classes_csv: str
    history_csv: str
    warnings: list[str]
    counts: dict[str, int]
    held: dict[str, dict]


def normalized_name(value):
    return " ".join((value or "").casefold().split())


def names_class(listed, name):
    """Match a whole class name inside a delimited Current Classes value."""
    name = normalized_name(name)
    return bool(name) and re.search(
        r"(?:^|[,;|/])\s*" + re.escape(name) + r"\s*(?:$|[,;|/])", normalized_name(listed)
    ) is not None


def suggest_members(names, linked, students):
    """Offer swimmers whose Current Classes lists the exact booked class name.

    Staff must confirm a suggestion. Families, vacancy counts and row positions
    never suggest anyone. A swimmer already linked to that class name is settled.
    """
    by_name = {}
    for cid, name in names.items():
        if normalized_name(name):
            by_name.setdefault(normalized_name(name), []).append(cid)
    suggestions = {}
    for row in students:
        sid = row["Student ID"].strip()
        listed = normalized_name(row["Current Classes"])
        if not listed or not sid.isascii() or not sid.isdigit():
            continue
        for name, ids in by_name.items():
            if names_class(listed, name) and not any((cid, sid) in linked for cid in ids):
                for cid in ids:
                    suggestions.setdefault(cid, []).append(sid)
    return {cid: sorted(set(ids)) for cid, ids in suggestions.items()}


def scope_links(links, class_ids, held=None):
    """Join exact string IDs. Hold a booking that cannot keep its verified members."""
    held = dict(held or {})
    members: dict[str, list[str]] = {cid: [] for cid in class_ids}
    history, counts = [], Counter()
    for row in links:
        status = row.get("status", "").strip().lower()
        cid, sid = row.get("class_id", "").strip(), row.get("swimmer_id", "").strip()
        if status == "archived":
            history.append(row)
        elif not cid.isascii() or not cid.isdigit():
            if status == "active":
                # One lost member could turn a pair into an individual.
                raise ValueError("An active enrollment link has a missing or invalid class ID. "
                                 "Correct it at the source.")
            counts["invalid"] += 1
        elif cid not in members:
            counts["outside"] += 1
        elif status in ENDED:
            counts["ended"] += 1
        elif status != "active":
            held.setdefault(cid, "unrecognized enrollment status. Verify it at the source")
        elif not sid.isascii() or not sid.isdigit():
            counts["invalid"] += 1
            held.setdefault(cid, "missing or invalid swimmer ID. Correct it at the source")
        elif sid not in members[cid]:
            members[cid].append(sid)
    places: dict[str, list[str]] = {}
    for cid, ids in members.items():
        if len(ids) > 2:
            held.setdefault(cid, "more than two registered swimmers. Groups cannot be split")
        for sid in ids:
            places.setdefault(sid, []).append(cid)
    for ids in places.values():
        if len(ids) > 1:
            for cid in ids:
                held.setdefault(cid, "a swimmer belongs to more than one booking at this time")
    return members, held, history, counts


def linked_instructors(links, listed):
    """Return active link instructors that Classes does not list for the booking.

    Classes decides the current assignment. A blank link instructor is normal.
    """
    found: dict[str, set[str]] = {}
    for row in links:
        cid, iid = row.get("class_id", "").strip(), (row.get("instructor_id") or "").strip()
        if row.get("status", "").strip().lower() == "active" and iid and iid not in listed.get(cid, set()):
            found.setdefault(cid, set()).add(iid)
    return {cid: sorted(ids) for cid, ids in found.items() if cid in listed}


def booking_type(size, members, verified):
    """Only a listed purchase says private. Headcount and vacancies never do."""
    if not verified or size not in BOOKING_TYPES or (size == "1" and members > 1):
        return "unknown"
    return BOOKING_TYPES[size]


def build_fixed_roster(classes_csv: str, enrollments_csv: str, *, held=None) -> RosterImport:
    reader = csv.DictReader(io.StringIO(classes_csv, newline=""))
    headers = list(reader.fieldnames or [])
    classes: dict[str, dict] = {}
    warnings = []
    assignments: dict[str, set[tuple[str, str]]] = {}
    for row in reader:
        class_id = row['class_id']
        iid = row.get('instructor_id', '').strip()
        name = row.get('instructor_name', '').strip()
        if iid or name:
            assignments.setdefault(class_id, set()).add((iid, name))
        row = {**row, "instructor_id": "", "instructor_name": ""}
        if class_id in classes and classes[class_id] != row:
            raise ValueError(f"Class {class_id} has conflicting class metadata")
        classes[class_id] = row

    validate_single_slot(classes.values())
    reader = csv.DictReader(io.StringIO(enrollments_csv, newline=""))
    history_headers = list(reader.fieldnames or [])
    links = list(reader)
    members, held, history_rows, scoped = scope_links(links, classes, held)
    if scoped["outside"]:
        warnings.append(f"{scoped['outside']} active enrollment links outside this import. "
                        "Not added to the roster.")
    if scoped["ended"]:
        warnings.append(f"{scoped['ended']} ended enrollment links excluded.")
    if scoped["invalid"]:
        warnings.append(f"{scoped['invalid']} enrollment links have a missing or invalid ID.")
    listed = {cid: {iid for iid, _ in assignments.get(cid, set())} for cid in classes}
    disagreements = linked_instructors(links, listed)
    for class_id, ids in disagreements.items():
        warnings.append(f"Class {class_id}: Classes lists {', '.join(sorted(listed[class_id])) or 'no instructor'} and an "
                        f"active enrollment link lists {', '.join(ids)}. The Classes assignment is used.")
    held_members = {}
    for class_id, reason in held.items():
        if class_id in classes:
            held_members[class_id] = dict(ids=members[class_id], reason=reason)
            members[class_id] = []
            ids = held_members[class_id]["ids"]
            if ids:
                warnings.append(f"Class {class_id} held. {reason[0].upper() + reason[1:]}. "
                                f"Linked swimmers {', '.join(ids)}.")

    for class_id, row in classes.items():
        row['existing_assignments'] = json.dumps(sorted(assignments.get(class_id, set())))
        if disagreements:
            row["link_instructors"] = json.dumps(disagreements.get(class_id, []))
        group = members[class_id]
        row["swimmer_1_id"] = group[0] if group else ""
        row["swimmer_2_id"] = group[1] if len(group) == 2 else ""
        if "booking_type" in row:
            row["booking_type"] = booking_type(row.get("size", ""), len(group), bool(row["booking_type"]))
        if held:
            row["roster_review"] = held.get(class_id, "")
        if not group and class_id not in held:
            warnings.append(f"Class {class_id}: missing active enrollment information; no swimmers assigned to this class.")

    output = io.StringIO(newline="")
    fields = [*headers, "swimmer_1_id", "swimmer_2_id", "existing_assignments"]
    if held:
        fields.append("roster_review")
    if disagreements:
        fields.append("link_instructors")
    writer = csv.DictWriter(output, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(classes.values())
    history = io.StringIO(newline="")
    writer = csv.DictWriter(history, fieldnames=history_headers, lineterminator="\n")
    writer.writeheader()
    writer.writerows(history_rows)
    counts = {
        "bookings": sum(bool(group) for group in members.values()),
        "swimmers": len({sid for group in members.values() for sid in group}),
        "empty_classes": sum(not group and cid not in held for cid, group in members.items()),
    }
    if held:
        counts["held_classes"] = len(held)
    return RosterImport(output.getvalue(), history.getvalue(), warnings, counts, held_members)
