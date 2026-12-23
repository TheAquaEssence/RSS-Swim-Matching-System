"""Reconcile an external assessment file with saved assessments and the current swimmers."""

import csv
import io
from datetime import date

from backend.csv_import import import_students, is_partner_students_csv
from core.age import parse_day
from core.roster_scope import validate_csv_shape
from core.swimmer_types import NON_RESPONSE_SWIMMER_TYPE_ID, is_non_response_swimmer_type

COLUMNS = {
    "swimmer_id": ("student id", "swimmer_id", "swimmer id", "student_id"),
    "first_name": ("first name", "student first name", "first_name"),
    "last_name": ("last name", "student last name", "last_name"),
    "dob": ("dob", "date of birth", "birth date"),
    "type": ("swimmer_type_id", "swimmer type", "assessment", "personality type", "swimmer_type_name", "type"),
    "assessment_date": ("assessment date", "assessment_date", "date assessed"),
}
SAVED = {"new", "newer", "dated"}
WRITES = SAVED | {"use_file"}


def read_roster(text):
    """Return IDs with the name and birth date used only to suggest a link."""
    if is_partner_students_csv(text):
        text, _ = import_students(text)
    validate_csv_shape(io.StringIO(text, newline=""), "Swimmers")
    roster = {}
    for row in csv.DictReader(io.StringIO(text, newline="")):
        sid = (row.get("swimmer_id") or "").strip()
        if not sid:
            continue
        if sid in roster:
            raise ValueError("Resolve duplicate Student IDs before linking assessments.")
        roster[sid] = dict(swimmer_id=sid, dob=(row.get("dob") or "").strip(),
                           name=_name(row.get("first_name"), row.get("last_name")))
    return roster


def _name(*parts):
    return " ".join(" ".join(part or "" for part in parts).split())


def _records(text):
    text = text.lstrip("\ufeff")
    validate_csv_shape(io.StringIO(text, newline=""), "Assessment")
    reader = csv.DictReader(io.StringIO(text, newline=""))
    headers = {" ".join((h or "").casefold().split()): h for h in reader.fieldnames or []}
    if sum(" ".join(h.casefold().split()) in COLUMNS["swimmer_id"] for h in reader.fieldnames or []) > 1:
        raise ValueError("Use only one Student ID column in the assessment file.")
    columns = {field: next((headers[alias] for alias in aliases if alias in headers), None)
               for field, aliases in COLUMNS.items()}
    if not columns["type"]:
        raise ValueError("The assessment file needs a swimmer type column, such as swimmer_type_id or Swimmer Type.")
    if not columns["swimmer_id"] and not (columns["first_name"] and columns["last_name"] and columns["dob"]):
        raise ValueError("The assessment file needs Student ID, or first name, last name and DOB to suggest links.")
    records = []
    for row in reader:
        if None in row or None in row.values():
            raise ValueError(f"Assessment file line {reader.line_num} has the wrong number of columns.")
        records.append((reader.line_num, {f: (row[c] or "").strip() if c else "" for f, c in columns.items()}))
    return records


def compare(saved, type_id, day):
    """Decide by assessment dates only. Import and update dates never count."""
    if saved is None:
        return "new"
    if not saved["active"]:
        return "removed"
    known, same = saved["assessment_date"] or "", saved["swimmer_type_id"] == type_id
    if same and (day == known or not day):
        return "duplicate"
    if same and not known:
        return "dated"
    if day and known and day != known:
        return "newer" if day > known else "older"
    return "conflict"


def reconcile(text, roster, saved, types, decisions=None, today=None):
    """Return one outcome per row, in file order, plus the versions to save."""
    names = {name.casefold(): tid for tid, name in types.items()}
    today = (today or date.today()).isoformat()
    decisions = decisions or {}
    state, entries, outcomes = dict(saved), {}, []

    def outcome(line, status, sid="", message="", **extra):
        outcomes.append(dict(line=line, status=status, swimmer_id=sid, message=message, **extra))

    for line, row in _records(text):
        sid, choice = row["swimmer_id"], decisions.get(str(line), {})
        type_id = row["type"] if row["type"] in types else names.get(row["type"].casefold(), "")
        day = parse_day(row["assessment_date"]) if row["assessment_date"] else None
        if not type_id:
            outcome(line, "invalid", sid if sid in roster else "", "Unknown swimmer type. Use an ID or name from the reference table.")
            continue
        if is_non_response_swimmer_type(type_id, types):
            outcome(line, "empty", sid if sid in roster else "", "No assessment result. Any saved assessment stays.")
            continue
        if row["assessment_date"] and (day is None or day.isoformat() > today):
            outcome(line, "invalid", sid if sid in roster else "", "Check the assessment date.")
            continue
        origin = "import"
        if sid and sid not in roster:
            # A name can never override an ID, even when it matches exactly.
            outcome(line, "unmatched", "", "Student ID not in the current swimmers. Not linked by name.")
            continue
        if not sid:
            name, born = _name(row["first_name"], row["last_name"]).casefold(), parse_day(row["dob"]) if row["dob"] else None
            found = sorted(r["swimmer_id"] for r in roster.values()
                           if name and born and r["name"].casefold() == name and r["dob"] == born.isoformat())
            sid = choice.get("link", "")
            if sid not in found:
                outcome(line, "suggested" if found else "unmatched", "",
                        "Confirm the swimmer. Name and birth date only suggest a link." if found
                        else "No Student ID and no swimmer with this name and birth date.", candidates=found)
                continue
            origin = "linked"
        day_text = day.isoformat() if day else ""
        current = state.get(sid)
        status = compare(current, type_id, day_text)
        if status in ("conflict", "removed") and choice.get("use") in ("file", "saved"):
            status = "use_file" if choice["use"] == "file" else "kept"
        messages = dict(
            new="New assessment.", newer="Newer assessment date. Replaces the saved assessment.",
            dated="Adds the assessment date.", duplicate="Already saved.", kept="Saved assessment kept.",
            older="Older than the saved assessment. The saved one stays.", use_file="File value chosen by staff.",
            conflict="Different types with a missing or equal assessment date. The saved one stays until you choose.",
            removed="Staff removed this assessment. It stays Unknown until you choose.")
        outcome(line, status, sid, messages[status], incoming=type_id, incoming_date=day_text,
                saved=current and current["swimmer_type_id"], saved_date=(current and current["assessment_date"]) or "",
                linked=origin == "linked")
        if status in WRITES:
            entry = dict(swimmer_id=sid, swimmer_type_id=type_id, assessment_date=day_text, origin=origin)
            entries[sid] = entry
            state[sid] = dict(entry, active=1)
    return outcomes, list(entries.values())


def apply_saved(students, saved, types=None):
    """Use confirmed assessments by exact Student ID and return any notices.

    A type supplied with the roster itself stays in use for that run.
    """
    notices = []
    for row in students:
        entry = saved.get(row["swimmer_id"].strip())
        if entry is None or types is not None and entry["swimmer_type_id"] not in types:
            continue
        supplied = (row.get("swimmer_type_id") or "").strip()
        if supplied in ("", NON_RESPONSE_SWIMMER_TYPE_ID):
            row["swimmer_type_id"] = entry["swimmer_type_id"]
        elif supplied != entry["swimmer_type_id"]:
            notices.append(f"Swimmer {row['swimmer_id']}: the roster supplies a different assessment than the saved one. "
                           "The roster value is used for this run.")
    return notices
