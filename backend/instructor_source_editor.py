"""Review and edit the matching profiles in a selected instructor file.

A blank value is unknown, never No. Opening a file only reads it, and saving
writes only the fields staff changed.
"""

import csv
import hashlib
import io
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from backend.csv_import import _split_person_name
from backend.instructor_source_schema import (
    EDITABLE_INSTRUCTOR_POSITION_VALUES,
    STYLE_COLOR_PROFILE_COLUMNS,
    is_editable_instructor_position,
    validate_trait_changes,
)
from backend.spreadsheet_import import read_tabular_file_text, write_tabular_file_text
from solvers.python_cpsat.engine.data_loader import _coerce_bool
from solvers.python_cpsat.engine.partial_roster import missing_instructor_fields

QUALIFICATION_COLUMNS = ("can_teach_babies", "can_teach_adults", "can_teach_adapted")
PROFILE_COLUMNS = STYLE_COLOR_PROFILE_COLUMNS + QUALIFICATION_COLUMNS
_MARKERS = ("used_default_profile", "profile_source")


def _read_table(path: Path) -> tuple[list[str], list[list[str]]]:
    rows = list(csv.reader(io.StringIO(read_tabular_file_text(path))))
    if not rows:
        raise ValueError("Instructor file is empty")

    headers = list(rows[0])
    while headers and not headers[-1].strip():
        headers.pop()
    if not headers:
        raise ValueError("Instructor file is missing headers")
    if len(headers) != len(set(headers)):
        raise ValueError("Instructor file has duplicate columns")

    width = len(headers)
    return headers, [(row + [""] * width)[:width] for row in rows[1:]]


def _write_table(path: Path, headers: list[str], rows: list[list[str]]) -> None:
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(headers)
    writer.writerows(rows)
    write_tabular_file_text(path, output.getvalue())


def _version(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _file_mode(headers: list[str]) -> str:
    if {"instructor_id", "first_name", "last_name"} <= set(headers):
        return "internal"
    if {"Name", "Status"} <= set(headers):
        return "partner"
    raise ValueError("Selected instructors file is not a supported internal or partner format")


def _is_editable(mode: str, row: dict[str, str]) -> bool:
    if mode == "internal":
        return any(value.strip() for value in row.values())
    if row["Status"].strip().lower() != "active":
        return False
    if "Position" in row:
        return is_editable_instructor_position(row["Position"])
    return row.get("Instructor", "").strip().lower() in {"1", "true", "yes", "y"}


def _holds_placeholders(row: dict[str, str]) -> bool:
    """Match the profile import, which also discards a marked row's values."""
    return (
        row.get("profile_source", "").strip() not in {"", "0"}
        or row.get("used_default_profile", "").strip().lower() not in {"", "0", "false", "no", "n"}
    )


def _profile_value(row: dict[str, str], field: str) -> str | bool | None:
    try:
        if field in QUALIFICATION_COLUMNS:
            return _coerce_bool(row.get(field), field, 0)
        return row.get(field, "").strip() or None
    except ValueError:
        return None


def _payload_row(number: int, mode: str, row: dict[str, str], trait_ids: dict[str, set[str]]) -> dict[str, Any]:
    if _holds_placeholders(row):
        row = {**row, **dict.fromkeys(PROFILE_COLUMNS, "")}
    if mode == "partner":
        row["first_name"], row["last_name"] = _split_person_name(" ".join(row["Name"].split()))
    profile = {field: _profile_value(row, field) for field in PROFILE_COLUMNS}
    return {
        "source_row_number": number,
        "instructor_id": row.get("instructor_id", row.get("Staff ID", "")).strip(),
        "name": " ".join(f"{row['first_name']} {row['last_name']}".split()),
        "position": " ".join(row.get("Position", "").split()),
        **profile,
        "missing_fields": missing_instructor_fields(
            {**row, **dict.fromkeys(_MARKERS, "")}, trait_ids
        ),
    }


def load_profiles(path: Path, trait_ids: dict[str, set[str]]) -> dict[str, Any]:
    """Read the editable profiles without changing the file."""
    version = _version(path)
    headers, rows = _read_table(path)
    mode = _file_mode(headers)
    instructors = [
        _payload_row(number, mode, record, trait_ids)
        for number, row in enumerate(rows, start=2)
        if _is_editable(mode, record := dict(zip(headers, row)))
    ]
    return {
        "ok": True,
        "mode": mode,
        "source_file_name": path.name,
        "source_version": version,
        "editable_count": len(instructors),
        "allowed_positions": list(EDITABLE_INSTRUCTOR_POSITION_VALUES),
        "instructors": instructors,
    }


def save_profiles(
    path: Path,
    trait_ids: dict[str, set[str]],
    source_version: str,
    updates: Sequence[Mapping[str, Any]],
    *, retired: dict[str, set[str]] | None = None,
) -> dict[str, Any]:
    """Write only the supplied fields, then return the saved profiles."""
    if _version(path) != source_version:
        raise ValueError("The instructor file changed after it was opened. Close this editor, then reopen it.")
    headers, rows = _read_table(path)
    mode = _file_mode(headers)

    changed = False
    for update in updates:
        number = update["source_row_number"]
        fields = {field: update[field] for field in PROFILE_COLUMNS if field in update}
        if number < 2 or number > len(rows) + 1:
            raise ValueError("An edited row is not in this instructor file. Reopen the editor.")
        record = dict(zip(headers, rows[number - 2]))
        if not _is_editable(mode, record):
            raise ValueError("An edited row is not an active instructor. Reopen the editor.")
        for field in STYLE_COLOR_PROFILE_COLUMNS:
            if fields.get(field) is not None:
                trait_id = str(fields[field]).strip()
                if trait_id not in trait_ids[field.split("_")[1]]:
                    raise ValueError("Choose a color and style from the current reference tables.")
                fields[field] = trait_id
        if not fields:
            continue
        if _holds_placeholders(record):
            # Staff never confirmed these values, so only their edits remain.
            record.update(dict.fromkeys(PROFILE_COLUMNS, ""))
        validate_trait_changes(record, fields, retired)
        record.update({
            field: "" if value is None else str(int(value)) if isinstance(value, bool) else value
            for field, value in fields.items()
        })
        record.update({marker: "0" for marker in _MARKERS if marker in record})
        # Blank fields keep the instructor incomplete without a marker.
        for field in PROFILE_COLUMNS:
            record.setdefault(field, "")
        headers.extend(field for field in record if field not in headers)
        rows[number - 2] = [record[header] for header in headers]
        changed = True

    if changed:
        _write_table(path, headers, [row + [""] * (len(headers) - len(row)) for row in rows])
    return load_profiles(path, trait_ids)
