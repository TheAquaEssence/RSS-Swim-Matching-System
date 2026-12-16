"""Build an immutable job input from the slot's selected instructor IDs."""

import csv
import io
from pathlib import Path

from backend.csv_import import INSTRUCTORS_INTERNAL_HEADERS, import_instructors
from backend.spreadsheet_import import read_tabular_file_text
from core.roster_scope import validate_csv_shape


def is_demo_source(path: Path) -> bool:
    """Recognize both installed resource copies and source-tree examples."""
    return any(parent.parts[-2:] in {("examples", "demo"), ("data", "app_samples")}
               for parent in path.resolve().parents)


class DuplicateInstructorID(ValueError):
    def __init__(self, iid: str, number: int):
        super().__init__(f"The instructor pool contains duplicate instructor_id on row {number}")
        self.instructor_id = iid


def _rows(text: str, key: str) -> dict[str, dict]:
    if "\x00" in text:
        raise ValueError("Invalid character in instructor CSV")
    reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
    headers = reader.fieldnames or []
    if key not in headers or len(set(headers)) != len(headers):
        raise ValueError(f"The instructor pool requires unique columns including {key}")
    rows = {}
    for row in reader:
        if None in row or None in row.values():
            raise ValueError(f"Instructor pool row {reader.line_num} has the wrong number of fields")
        iid = row[key].strip()
        if not iid:
            raise ValueError(f"The instructor pool has a missing {key} on row {reader.line_num}")
        if iid in rows:
            raise DuplicateInstructorID(iid, reader.line_num)
        row[key] = iid
        rows[iid] = row
    return rows


def read_instructor_pool(source: Path, warnings: list[str]) -> dict[str, dict]:
    """Parse the same selected file for the readiness panel and generation."""
    try:
        text = read_tabular_file_text(source)
    except Exception as exc:
        raise ValueError("Could not read the selected instructor pool. Select a readable CSV or workbook.") from exc
    try:
        validate_csv_shape(io.StringIO(text, newline=""), "Instructor pool")
        headers = next(csv.reader(io.StringIO(text)), [])
        if "Staff ID" in headers:
            if "instructor_id" in headers:
                raise ValueError("Choose one instructor ID column for this pool")
            text, messages = import_instructors(text, preserve_missing=True)
            warnings.extend(messages)
        selected = _rows(text, "instructor_id")
    except csv.Error as exc:
        raise ValueError("Check the instructor pool CSV format") from exc

    for iid in selected:
        if not iid.isascii() or not iid.isdigit():
            raise ValueError("The instructor pool requires numeric instructor_id strings")
    return selected


def available_for_slot(identity: dict) -> bool:
    return identity.get("available_for_slot", "1") == "1"


def prepare_instructor_pool(
    source: Path,
    destination: Path,
    warnings: list[str],
    saved_profiles: str | None,
) -> None:
    """Use either saved profiles or explicit CSV profiles, never a mixture."""
    selected = read_instructor_pool(source, warnings)
    if not selected:
        warnings.append("The instructor pool is empty. Select available instructors for this slot.")
    elif saved_profiles is None and "primary_color_id" not in next(iter(selected.values())):
        warnings.append("Enable saved profiles to match an ID list, or select a complete instructor CSV.")
    if saved_profiles is not None:
        try:
            profiles = _rows(saved_profiles, "instructor_id") if saved_profiles else {}
        except (ValueError, csv.Error) as exc:
            raise ValueError("Could not load saved profiles for the selected pool. Check the database.") from exc
        if not profiles:
            warnings.append("The instructor database is empty. Import and complete the selected profiles.")
    else:
        profiles = selected

    with destination.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=INSTRUCTORS_INTERNAL_HEADERS, extrasaction="ignore")
        writer.writeheader()
        for iid, identity in selected.items():
            # A class can introduce an identity for review without selecting it.
            if not available_for_slot(identity):
                warnings.append(f"Instructor {iid} is not in the available pool for this slot.")
                row = None
            else:
                row = profiles.get(iid)
                if row is None:
                    warnings.append(f"No saved profile for instructor {iid}. Import and complete their profile.")
            if row is None:
                # Keep the ID visible in the worker's excluded-instructor report.
                row = {"instructor_id": iid, "profile_source": "1"}
            # The report reader expects these optional columns. Missing
            # certification must never become a positive assertion.
            writer.writerow({**row, "is_team_captain": row.get("is_team_captain") or "0",
                             "can_teach_NL": row.get("can_teach_NL") or "0"})
