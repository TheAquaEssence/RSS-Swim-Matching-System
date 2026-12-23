"""
CSV Import Adapter — AquaEssence
Converts industry partner CSV exports into the internal format expected by the solver.

Handles:
  - Classes.csv  (partner)  →  classes.csv  (internal)
  - Students.csv (partner)  →  swimmers.csv (internal)
  - ActiveStaff   (partner) →  instructors.csv (internal)

Known gaps (to be filled by future work):
  - classes:  cat_2 has no source in the partner export (left blank)
  - swimmers: swimmer_type_id has no source — defaults to Non-Response / Unknown
  - swimmers: current RSS level and age need explicit values. Unconfirmed blank
              Special Needs fields require review. Notes counts contain no requests.
  - instructors: colors/styles/certifications are not present in ActiveStaff;
                 matching and profile imports preserve missing values
  - historical_pairings.csv — no partner export exists; TBD data source
"""

import csv
import io
import re
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta

from backend.student_conversion import normalize_needs
from core.age import parse_day
from core.instructor_profile import PROFILE_FIELDS, is_placeholder
from core.swimmer_types import NON_RESPONSE_SWIMMER_TYPE_ID, NON_RESPONSE_SWIMMER_TYPE_NAME
from backend.instructor_source_schema import (
    CERTIFICATION_PROFILE_COLUMNS,
    EDITABLE_INSTRUCTOR_POSITION_VALUES,
    STYLE_COLOR_PROFILE_COLUMNS,
    is_editable_instructor_position,
)

# Header sets used to detect partner format vs internal format
_PARTNER_CLASSES_HEADERS  = {"Class ID", "Class", "Instructors", "Days", "Start Time", "End Time"}
_PARTNER_STUDENTS_HEADERS = {"Student First Name", "Student Last Name", "Family", "DOB"}
_PARTNER_INSTRUCTORS_HEADERS = {"Staff ID", "Name", "Status", "Instructor"}
_INTERNAL_CLASSES_HEADERS  = {"class_id", "instructor_name", "day_of_week"}
_INTERNAL_STUDENTS_HEADERS = {"swimmer_id", "swimmer_type_id", "skill_level"}


def is_partner_classes_csv(csv_text: str) -> bool:
    """Return True if the CSV looks like the partner Classes export format."""
    try:
        headers = set(next(csv.reader(io.StringIO(csv_text))))
        return bool(_PARTNER_CLASSES_HEADERS & headers)
    except Exception:
        return False


def is_partner_students_csv(csv_text: str) -> bool:
    """Return True if the CSV looks like the partner Students export format."""
    try:
        headers = set(next(csv.reader(io.StringIO(csv_text.lstrip("\ufeff")))))
        return not _INTERNAL_STUDENTS_HEADERS <= headers and bool(_PARTNER_STUDENTS_HEADERS & headers)
    except Exception:
        return False


def is_partner_instructors_csv(csv_text: str) -> bool:
    """Return True if the CSV looks like the partner ActiveStaff export format."""
    try:
        headers = set(next(csv.reader(io.StringIO(csv_text))))
        return "instructor_id" not in headers and bool(_PARTNER_INSTRUCTORS_HEADERS & headers)
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _parse_partner_date(date_str: str) -> str:
    """Normalize Jackrabbit grid dates and Excel dates, preserving unknown formats."""
    s = str(date_str).strip()
    if s.isdigit():
        try:
            serial = int(s)
            excel_epoch = datetime(1899, 12, 30)
            return (excel_epoch + timedelta(days=serial)).strftime("%Y-%m-%d")
        except ValueError:
            pass
    for fmt in ("%m/%d/%Y", "%m/%d/%y", "%b %d, %Y"):
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return s


def _parse_age(age_str: str) -> float | str:
    """Keep an explicit age of zero distinct from missing or invalid input."""
    value = age_str.strip()
    match = re.fullmatch(r"(\d{1,3})\s*yrs?,?\s*(\d{1,2})\s*mths?", value, re.IGNORECASE)
    if match:
        years, months = map(int, match.groups())
        if months >= 12:
            return ""
        age = round(years + months / 12, 2)
    else:
        try:
            age = float(value)
        except ValueError:
            return ""
    return age if 0 <= age <= 100 else ""


def _age_evidence(row: dict, age: float | str) -> dict[str, str]:
    """Keep the precision and birth date an older export supplies. It has no reference date."""
    text = (row.get("Age") or "").strip()
    raw = (row.get("DOB") or "").strip()
    born = _parse_partner_date(raw) if raw else ""
    if parse_day(born) is None:
        born = ""
    precision = ""
    if age != "":
        precision = "months" if re.search("[a-z]", text, re.IGNORECASE) else "decimal_years" if "." in text else "years"
    return {"dob": born, "age_precision": precision, "age_reference_date": "",
            "age_capture": "" if precision else "blank" if not text else "failed"}


def _split_instructors(raw: str) -> list[str]:
    """
    Split a possibly multi-value Instructors cell into individual names.
    e.g. '"Nikki L., Creek H., Olivia R."' → ['Nikki L.', 'Creek H.', 'Olivia R.']
    Single name cells are returned as a one-element list.
    """
    raw = raw.strip().strip('"')
    if not raw:
        return []
    # Split on comma+space only when followed by a word char (catches "First L., ...")
    parts = re.split(r",\s+(?=[A-Za-z])", raw)
    return [p.strip() for p in parts if p.strip()]


def _split_person_name(raw: str) -> tuple[str, str]:
    """Split a full name into first and last name parts."""
    normalized = " ".join(str(raw).strip().split())
    if not normalized:
        return "", ""
    if "," in normalized:
        last, first = [part.strip() for part in normalized.split(",", 1)]
        return first, last
    parts = normalized.split()
    if len(parts) == 1:
        return parts[0], ""
    return parts[0], " ".join(parts[1:])


def _get_first_present_value(row: dict, *column_names: str) -> str:
    """Return the first non-blank value from the provided column names."""
    for column_name in column_names:
        value = str(row.get(column_name, "")).strip()
        if value:
            return value
    return ""


def _is_truthy_export_value(value) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes", "y"}


# Normalised names we recognise as a "special needs" column in partner exports.
_SPECIAL_NEEDS_COLUMN_VARIANTS = {
    "special needs",
    "has special needs",
    "special need",
    "adapted",
    "disabilities",
    "disability",
}


def _find_special_needs_column(fieldnames: Sequence[str] | None) -> str | None:
    """Reject conflicting candidate columns instead of silently choosing one."""
    columns = [
        col for col in fieldnames or []
        if col.strip().lower().replace("_", " ") in _SPECIAL_NEEDS_COLUMN_VARIANTS
    ]
    if len(columns) > 1:
        raise ValueError("Partner Students CSV has multiple Special Needs columns")
    return columns[0] if columns else None


def _parse_profile_flag(value) -> int | str:
    """Return 1 or 0, or a blank when the export does not state the value."""
    normalized = str(value or "").strip().lower()
    if normalized in {"1", "true", "yes", "y"}:
        return 1
    return 0 if normalized in {"0", "false", "no", "n"} else ""


def _parse_profile_id(value: str | None) -> str:
    return (value or "").strip()


# ---------------------------------------------------------------------------
# Classes import
# ---------------------------------------------------------------------------

CLASSES_INTERNAL_HEADERS = [
    "class_id",
    "start_time",
    "end_time",
    "day_of_week",
    "location",
    "class_name",
    "session",
    "instructor_id",    # Jackrabbit staff xID — used directly by DataLoader (no name matching)
    "instructor_name",  # Human-readable; DataLoader falls back to this if instructor_id absent
    "open",
    "size",
    "status",
    "cat_1",
    "cat_2",        # No source in partner export — left blank
    "start_date",
    "end_date",
    "booking_type",
]


def import_classes(partner_csv_text: str, *, verified_sizes: bool = False) -> tuple[str, list[str]]:
    """
    Convert a partner Classes.csv string into the internal classes.csv format.

    Returns:
        (csv_text, warnings)
        csv_text  — the converted CSV as a string, ready to write to a file
        warnings  — list of non-fatal issues found during conversion
    """
    warnings: list[str] = []
    reader = csv.DictReader(io.StringIO(partner_csv_text))

    headers = set(reader.fieldnames or [])
    required = {"Class ID", "Location", "Status", "Session", "Start Date", "End Date",
                "Days", "Start Time", "End Time", "Instructors", "Cat 1", "Open", "Size"}
    missing = required - headers
    if "Class" not in headers and "Current Classes" not in headers:
        missing.add("Class")
    if missing:
        raise ValueError(f"Partner Classes CSV is missing required columns: {sorted(missing)}")

    out_rows: list[dict] = []
    seen_assignments: dict[tuple[str, ...], dict] = {}

    for row_num, row in enumerate(reader, start=2):  # row 1 is header
        if None in row or None in row.values():
            raise ValueError(f"Class row {row_num}: check CSV fields against the header")
        status = row.get("Status", "").strip()
        class_name = _get_first_present_value(row, "Class", "Current Classes", "Description")
        if status.lower() != "active":
            warnings.append(f"Row {row_num}: skipped (Status={status!r})")
            continue

        class_id_raw = row.get("Class ID", "").strip()
        if not class_id_raw.isascii() or not class_id_raw.isdigit():
            raise ValueError(f"Row {row_num}: a numeric Class ID is required for every active class")
        class_id = class_id_raw

        raw_instructors = row.get("Instructors", "").strip()
        instructor_names = _split_instructors(raw_instructors)

        if not instructor_names:
            instructor_names = [""]

        # instructor_id column: Jackrabbit staff xID(s), comma-separated for splits.
        # When present the DataLoader uses it directly; instructor_name is kept for
        # human readability only.
        raw_instructor_ids = [
            iid.strip()
            for iid in row.get("instructor_id", "").split(",")
            if iid.strip()
        ]

        # A missing display name must never hide a supplied instructor ID.
        if len(raw_instructor_ids) > len(instructor_names):
            instructor_names.extend([""] * (len(raw_instructor_ids) - len(instructor_names)))

        # One output row per instructor (multi-instructor classes get split).
        if len(instructor_names) > 1:
            warnings.append(
                f"Row {row_num}: class {class_id} has {len(instructor_names)} "
                f"instructors — split into {len(instructor_names)} rows"
            )

        start_time = row.get("Start Time", "").strip()
        end_time = row.get("End Time", "").strip()
        if not start_time or not end_time:
            raise ValueError(f"Class {class_id}: supply both Start Time and End Time")

        for i, instructor in enumerate(instructor_names):
            # Prefer per-split xID; fall back to the single xID for all splits
            instr_id = (
                raw_instructor_ids[i] if i < len(raw_instructor_ids)
                else (raw_instructor_ids[0] if raw_instructor_ids else "")
            )
            # instructor_name is kept only for human readability alongside the xID.
            # If no xID is available, blank the name too — name-only rows are not
            # supported; the DataLoader requires instructor_id for matching.
            instr_name = instructor if instr_id else ""
            assignment_key = (
                (class_id, instr_id)
                if instr_id
                else (class_id, "", instructor.casefold(), str(i))
            )
            converted = {
                "class_id":        class_id,
                "start_time":      start_time,
                "end_time":        end_time,
                "day_of_week":     row.get("Days", "").strip(),
                "location":        row.get("Location", "").strip(),
                "class_name":      class_name,
                "session":         row.get("Session", "").strip(),
                "instructor_id":   instr_id,
                "instructor_name": instr_name,
                "open":            row.get("Open", "0").strip(),
                "size":            row.get("Size", "0").strip(),
                "status":          status,
                "cat_1":           row.get("Cat 1", "").strip(),
                "cat_2":           "",
                "start_date":      _parse_partner_date(row.get("Start Date", "")),
                "end_date":        _parse_partner_date(row.get("End Date", "")),
                # An older export can derive Size from the class name. Leave its type open.
                "booking_type":    {"1": "private", "2": "semi-private"}.get(
                    row.get("Size", "").strip(), "unknown") if verified_sizes else "",
            }
            if assignment_key in seen_assignments:
                if converted != seen_assignments[assignment_key]:
                    raise ValueError(f"Class {class_id} has conflicting class metadata")
                warnings.append(f"Row {row_num}: duplicate assignment for class {class_id} skipped")
                continue
            seen_assignments[assignment_key] = converted
            out_rows.append(converted)

    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=CLASSES_INTERNAL_HEADERS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(out_rows)

    return output.getvalue(), warnings


# ---------------------------------------------------------------------------
# Students import
# ---------------------------------------------------------------------------

SWIMMERS_INTERNAL_HEADERS = [
    "swimmer_id",
    "first_name",
    "last_name",
    "swimmer_type_id",
    "skill_level",
    "age",
    "has_special_needs",
    "special_needs_details",
    "pair_id",
    "registered_class_name",
    # Evidence behind the values above. See core/age.py and core/rss_level.py.
    "dob",
    "age_precision",
    "age_reference_date",
    "age_capture",
    "support_evidence",
    "rss_evidence",
]


def _parse_exported_skill_level(row: dict) -> int | str:
    """Only use an explicit, consistent current RSS level, never a class label."""
    levels = set()
    for column in ("Skill Level", "RSS Level", "Level"):
        value = (row.get(column) or "").strip()
        if not value:
            continue
        match = re.fullmatch(r"(?:(?:RSS|Ready Set Swim)\s*)?(\d{1,2})", value, re.IGNORECASE)
        if not match or not 1 <= int(match[1]) <= 12:
            return ""
        levels.add(int(match[1]))
    return levels.pop() if len(levels) == 1 else ""


def import_students(
    partner_csv_text: str,
    *,
    verified_capture_statuses: bool = False,
    support: Mapping[str, tuple[str, str]] | None = None,
    special_needs_capture: Mapping[str, bool] | None = None,
    preserve_missing: bool = True,
    allow_class_level_inference: bool = False,
    evidence: Mapping[str, Mapping[str, str]] | None = None,
) -> tuple[str, list[str]]:
    """Convert active Jackrabbit students and return operator review messages.

    Optional capture evidence is keyed by the exact student ID. True confirms
    capture, False indicates failure. Version 1 supplies no such evidence.
    Version 3 supplies normalized age and skill evidence. General notes are
    never imported, because matching does not use them.
    The two legacy policy keywords remain accepted for callers of the old
    adapter. Neither can enable fabricated defaults or class inference.
    """
    warnings: list[str] = []
    reader = csv.DictReader(io.StringIO(partner_csv_text.lstrip("\ufeff"), newline=""), strict=True)
    required = {"Student ID", "Student First Name", "Student Last Name", "Status", "Family"}
    headers = reader.fieldnames or []
    missing = required - set(headers)
    if missing:
        raise ValueError(f"Partner Students CSV is missing required columns: {sorted(missing)}")
    if len(headers) != len(set(headers)):
        raise ValueError("Partner Students CSV has duplicate columns")

    special_needs_col = _find_special_needs_column(headers)
    capture = special_needs_capture or {}
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=SWIMMERS_INTERNAL_HEADERS)
    writer.writeheader()
    imported = 0
    unresolved_levels = 0
    # Non-Active students are routine in full exports — count them and emit a
    # single summary warning instead of one line per skipped row.
    skipped_statuses: dict[str, int] = {}

    for row_num, row in enumerate(reader, start=2):
        if None in row:
            raise ValueError(f"Partner Students CSV row {row_num} has extra fields")
        status = (row.get("Status") or "").strip()
        if status.lower() != "active":
            key = "not active" if verified_capture_statuses else status or "(blank)"
            skipped_statuses[key] = skipped_statuses.get(key, 0) + 1
            continue

        swimmer_id = (row.get("Student ID") or "").strip()
        if not swimmer_id:
            warnings.append(f"Row {row_num}: skipped — missing Student ID (Jackrabbit xID required)")
            continue
        if not swimmer_id.isascii() or not swimmer_id.isdigit():
            warnings.append(f"Row {row_num}: skipped — Student ID is not a valid integer")
            continue

        first_name = (row.get("Student First Name") or "").strip()
        last_name = (row.get("Student Last Name") or "").strip()
        if not first_name or not last_name:
            warnings.append(f"Row {row_num}: complete the name for swimmer {swimmer_id}.")

        label = (f"Student row {row_num} ({swimmer_id})" if verified_capture_statuses
                 else f"Row {row_num}: {first_name} {last_name} ({swimmer_id})")
        captured = capture.get(swimmer_id)
        if verified_capture_statuses:
            # Only the versioned bundle validator verifies text/status consistency.
            captured = row["Special Needs Capture Status"] in {"captured", "blank"}
        needs, details = normalize_needs(row, special_needs_col, captured)
        support_evidence = ""
        if verified_capture_statuses:
            special, disabilities = (support or {}).get(
                swimmer_id, (row["Special Needs Capture Status"], "not_captured")
            )
            support_evidence = f"special_needs:{special},disabilities:{disabilities}"
            if "captured" in (special, disabilities):
                needs = True
            elif (special, disabilities) == ("blank", "blank"):
                needs = False
            else:
                needs = ""
            if needs is not False:
                problem = "Data capture failed. " if "failed" in (special, disabilities) else ""
                decision = "Unknown. " if needs == "" else ""
                warnings.append(f"{label}: {problem}Special Needs {special}, Disabilities {disabilities}. "
                                f"{decision}Use adapted-qualified staff only.")
        elif needs == "":
            warnings.append(f"{label}: adapted requirement unknown. Use adapted-qualified staff until confirmed.")

        age = _parse_age(row.get("Age") or "")
        details_known = dict((evidence or {}).get(swimmer_id) or _age_evidence(row, age))
        if age == "" and not details_known["dob"]:
            warnings.append(f"{label}: age unknown. Use staff qualified for babies and adults until confirmed.")
        skill_level = _parse_exported_skill_level(row)
        if skill_level == "" and not details_known.get("rss_evidence"):
            unresolved_levels += 1
            warnings.append(f"{label}: enter the current RSS skill_level (1–12) for this booking.")

        writer.writerow({
            "swimmer_id": swimmer_id,
            "first_name": first_name,
            "last_name": last_name,
            "swimmer_type_id": NON_RESPONSE_SWIMMER_TYPE_ID,
            "skill_level": skill_level,
            "age": age,
            "has_special_needs": needs,
            "special_needs_details": details,
            "pair_id": "",
            "registered_class_name": (row.get("Current Classes") or "").strip(),
            "support_evidence": support_evidence,
            **details_known,
        })
        imported += 1

    if skipped_statuses:
        total_skipped = sum(skipped_statuses.values())
        breakdown = ", ".join(
            f"{status}: {n}" for status, n in sorted(skipped_statuses.items())
        )
        warnings.append(
            f"Skipped {total_skipped} student(s) with non-Active status ({breakdown}) — "
            "only Active students are imported."
        )

    if unresolved_levels:
        warnings.append(
            f"skill_level is unresolved for {unresolved_levels} of {imported} "
            "imported swimmer(s). Their fixed groups will remain unassigned until corrected."
        )

    if imported:
        warnings.append(
            f"Defaulted swimmer_type_id to {NON_RESPONSE_SWIMMER_TYPE_NAME} "
            f"(id={NON_RESPONSE_SWIMMER_TYPE_ID}) for imported students without survey data"
        )

    return output.getvalue(), warnings


# ---------------------------------------------------------------------------
# Instructors import
# ---------------------------------------------------------------------------

INSTRUCTORS_INTERNAL_HEADERS = [
    "instructor_id",
    "first_name",
    "last_name",
    "primary_color_id",
    "secondary_color_id",
    "primary_style_id",
    "secondary_style_id",
    "is_team_captain",
    "can_teach_NL",
    "can_teach_babies",
    "can_teach_adults",
    "can_teach_adapted",
    "used_default_profile",
    "profile_source",
]

def import_instructors(partner_csv_text: str) -> tuple[str, list[str]]:
    """Convert a partner ActiveStaff export into the internal instructors.csv format.

    Profile fields the export does not supply stay blank. The
    ``available_for_slot`` column separates active staff from class-only
    identities.
    """
    warnings: list[str] = []
    reader = csv.DictReader(io.StringIO(partner_csv_text))

    required = {"Staff ID", "Name", "Status"}
    headers = reader.fieldnames or []
    if len(headers) != len(set(headers)):
        raise ValueError("Duplicate staff columns")
    missing = required - set(headers)
    if missing:
        raise ValueError(f"Partner instructors file is missing required columns: {sorted(missing)}")

    out_rows: list[dict] = []
    seen_ids: set[str] = set()
    has_position_column = "Position" in (reader.fieldnames or [])

    for row_num, row in enumerate(reader, start=2):
        instructor_id_raw = (row.get("Staff ID") or "").strip()
        if None in row or None in row.values():
            raise ValueError(f"Row {row_num}: wrong number of staff fields")
        if not instructor_id_raw.isascii() or not instructor_id_raw.isdigit():
            raise ValueError(f"Row {row_num}: a numeric Staff ID is required")
        if instructor_id_raw in seen_ids:
            raise ValueError(f"Row {row_num}: duplicate Staff ID")
        seen_ids.add(instructor_id_raw)
        status = str(row.get("Status", "")).strip()
        if status and status.lower() != "active":
            warnings.append(f"Row {row_num}: skipped (staff status is not active)")
            continue

        instructor_id = instructor_id_raw

        position = " ".join(str(row.get("Position", "")).split())
        if has_position_column and position:
            if not is_editable_instructor_position(position):
                warnings.append(
                    f"Row {row_num}: skipped (expected a position from {list(EDITABLE_INSTRUCTOR_POSITION_VALUES)})"
                )
                continue
        elif (
            str(row.get("Instructor", "")).strip()
            and not _is_truthy_export_value(row.get("Instructor", ""))
        ):
            warnings.append(f"Row {row_num}: skipped (Instructor flag is not truthy)")
            continue

        raw_name = " ".join(str(row.get("Name", "")).split())
        if not raw_name:
            warnings.append(
                f"Row {row_num}: Staff ID {instructor_id} has no name — identity retained "
                "with blank descriptive fields for review"
            )

        first_name, last_name = _split_person_name(raw_name)
        incomplete = placeholder = is_placeholder(row)

        profile: dict[str, int | str] = {}
        for field in STYLE_COLOR_PROFILE_COLUMNS:
            # Nobody confirmed the values of a marked row.
            profile[field] = "" if placeholder else _parse_profile_id(row.get(field))
            incomplete = incomplete or profile[field] == ""
        for field in CERTIFICATION_PROFILE_COLUMNS:
            profile[field] = "" if placeholder else _parse_profile_flag(row.get(field))
            # The export need not state these two. An unreadable value still needs review.
            optional = field in {"is_team_captain", "can_teach_NL"} and not str(row.get(field) or "").strip()
            incomplete = incomplete or (profile[field] == "" and not optional)

        out_rows.append({
            "instructor_id": instructor_id,
            "first_name": first_name,
            "last_name": last_name,
            **profile,
            "used_default_profile": int(incomplete),
            # Partly known profiles keep their values. Only empty ones stay unconfirmed.
            "profile_source": (2 if any(profile[f] != "" for f in PROFILE_FIELDS) else 1) if incomplete else 0,
            # Class-supplemented identities have no active staff selection.
            "available_for_slot": int(status.lower() == "active"),
        })

    output = io.StringIO()
    writer = csv.DictWriter(
        output, fieldnames=[*INSTRUCTORS_INTERNAL_HEADERS, "available_for_slot"], lineterminator="\n"
    )
    writer.writeheader()
    writer.writerows(out_rows)

    if any(row["used_default_profile"] for row in out_rows):
        warnings.append(
            "Jackrabbit staff identities have incomplete matcher-owned profile fields; "
            "review colors, styles, and teaching qualifications before matching"
        )

    return output.getvalue(), warnings


# ---------------------------------------------------------------------------
# Historical pairings generator
# ---------------------------------------------------------------------------

def generate_historical_pairings(
    classes_filled_csv_text: str,
    session: str,
) -> tuple[str, list[str]]:
    """
    Build historical_pairings.csv from a completed session's classes_filled.csv.

    A generated proposal is never evidence of a lesson taught.
    Unfilled class rows (no swimmer_1_id) are skipped.

    Args:
        classes_filled_csv_text: Contents of classes_filled.csv from the last solver run.
        session: Session label for the output rows, e.g. "2026-Spring".

    Returns:
        (csv_text, warnings)
    """
    warnings: list[str] = []
    reader = csv.DictReader(io.StringIO(classes_filled_csv_text))

    required = {"instructor_id", "swimmer_1_id"}
    missing = required - set(reader.fieldnames or [])
    if missing:
        raise ValueError(
            f"classes_filled.csv is missing required columns: {sorted(missing)}. "
            "Ensure the file comes from a completed solver run."
        )

    out_rows: list[dict] = []
    skipped = 0

    for row in reader:
        instructor_id = row.get("instructor_id", "").strip()
        swimmer_1_id = row.get("swimmer_1_id", "").strip()

        if not instructor_id or not swimmer_1_id:
            skipped += 1
            continue

        for sid in (swimmer_1_id, row.get("swimmer_2_id", "").strip()):
            if sid:
                out_rows.append(dict(swimmer_id=sid, instructor_id=instructor_id,
                                     session=session, history_version="1", evidence="proposal"))

    if skipped:
        warnings.append(f"{skipped} unfilled class slot(s) skipped (no swimmer assigned).")

    if not out_rows:
        warnings.append(
            "No pairings were generated — classes_filled.csv contained no assigned swimmers."
        )

    from backend.history_reduction import history_csv
    return history_csv(out_rows), warnings
