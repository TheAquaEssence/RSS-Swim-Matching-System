"""Convert enrollment links into immutable groups, separately from history."""

import csv
import io
import json
from dataclasses import dataclass

from core.roster_scope import validate_single_slot


@dataclass(frozen=True)
class RosterImport:
    classes_csv: str
    history_csv: str
    warnings: list[str]
    counts: dict[str, int]


def build_fixed_roster(classes_csv: str, enrollments_csv: str, *, held=None) -> RosterImport:
    held = held or {}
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
        class_id = row["class_id"]
        if class_id in classes and classes[class_id] != row:
            raise ValueError(f"Class {class_id} has conflicting class metadata")
        classes[class_id] = row

    validate_single_slot(classes.values())
    links = csv.DictReader(io.StringIO(enrollments_csv, newline=""))
    history_headers = list(links.fieldnames or [])
    history_rows = []
    members: dict[str, list[str]] = {class_id: [] for class_id in classes}
    swimmer_classes: dict[str, str] = {}
    for number, row in enumerate(links, start=2):
        status = row.get("status", "").strip().lower()
        if status == "archived":
            history_rows.append(row)
            continue
        if status != "active":
            raise ValueError(f"Enrollment row {number}: specify active or archived status")
        class_id = row.get("class_id", "").strip()
        if not class_id.isascii() or not class_id.isdigit():
            raise ValueError(f"Enrollment row {number}: missing or invalid class_id")
        swimmer_id = row.get("swimmer_id", "").strip()
        if class_id not in classes:
            warnings.append(f"Enrollment row {number}: class is outside this import; not added to the roster.")
            continue
        if not swimmer_id.isascii() or not swimmer_id.isdigit():
            raise ValueError(f"Enrollment row {number}: missing or invalid swimmer ID for class {class_id}")
        previous = swimmer_classes.get(swimmer_id)
        if previous is not None and previous != class_id:
            raise ValueError(f"Swimmer {swimmer_id} belongs to multiple classes in this import")
        swimmer_classes[swimmer_id] = class_id
        if swimmer_id not in members[class_id]:
            members[class_id].append(swimmer_id)
        if len(members[class_id]) > 2:
            raise ValueError(f"Class {class_id} has more than two registered swimmers; groups cannot be split")

    for class_id, row in classes.items():
        row['existing_assignments'] = json.dumps(sorted(assignments.get(class_id, set())))
        group = members[class_id]
        row["swimmer_1_id"] = group[0] if group else ""
        row["swimmer_2_id"] = group[1] if len(group) == 2 else ""
        if held:
            row["roster_review"] = held.get(class_id, "")
        if not group and class_id not in held:
            warnings.append(f"Class {class_id}: missing active enrollment information; no swimmers assigned to this class.")

    output = io.StringIO(newline="")
    fields = [*headers, "swimmer_1_id", "swimmer_2_id", "existing_assignments"]
    if held:
        fields.append("roster_review")
    writer = csv.DictWriter(output, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(classes.values())
    history = io.StringIO(newline="")
    writer = csv.DictWriter(history, fieldnames=history_headers, lineterminator="\n")
    writer.writeheader()
    writer.writerows(history_rows)
    counts = {
        "bookings": sum(bool(group) for group in members.values()),
        "swimmers": len(swimmer_classes),
        "empty_classes": sum(not group and cid not in held for cid, group in members.items()),
    }
    if held:
        counts["held_classes"] = len(held)
    return RosterImport(output.getvalue(), history.getvalue(), warnings, counts)
