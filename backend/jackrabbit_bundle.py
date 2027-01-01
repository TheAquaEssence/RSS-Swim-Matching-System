"""Versioned interchange contract for Jackrabbit Exporter bundles."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from backend.jackrabbit_staging import Staging


BUNDLE_FORMAT = "aqua-essence-jackrabbit-export"
SUPPORTED_FORMAT_VERSIONS = (1, 2, 3, 4)
EXPORTER_NAME = "Jackrabbit Exporter"
SIDECAR_FORMAT = "aqua-essence-jackrabbit-evidence"
EXPECTED_BUNDLE_FILENAME = "aqua_essence_jackrabbit_export.json"
MAX_BUNDLE_BYTES = 25 * 1024 * 1024

STUDENTS_FILE = "jackrabbit_students.csv"
CLASSES_FILE = "jackrabbit_classes.csv"
STAFF_FILE = "jackrabbit_staff.csv"
PAIRINGS_FILE = "jackrabbit_pairings.csv"

FILE_HEADERS: dict[str, tuple[str, ...]] = {
    STUDENTS_FILE: (
        "Student ID", "Student First Name", "Student Last Name", "Family",
        "Status", "DOB", "Age", "Current Classes", "Skill Level", "Notes",
        "Special Needs",
    ),
    CLASSES_FILE: (
        "Class ID", "Class", "instructor_id", "Instructors", "Days",
        "Start Time", "End Time", "Location", "Status", "Session",
        "Start Date", "End Date", "Cat 1", "Open", "Size",
    ),
    STAFF_FILE: ("Staff ID", "Name", "Status", "Position", "Instructor"),
    PAIRINGS_FILE: (
        "swimmer_id", "class_id", "instructor_id", "class_name", "session",
        "status",
    ),
}
# Version 4 is version 2 plus this file and a Disabilities status. It carries no evidence.
DISABILITIES_STATUS = "Disabilities Capture Status"
PAST_CLASSES_FILE = "jackrabbit_past_classes.csv"
PAST_CLASS_HEADERS = (
    "swimmer_id", "capture_status", "class_id", "class_name", "session",
    "instructor_ids", "instructor_status", "enroll_date", "drop_date",
    "drop_reason", "class_start_date", "class_end_date", "days", "class_time",
)
CAPTURE_FIELDS = ("Notes", "Special Needs")
CAPTURE_STATUSES = frozenset({"captured", "blank", "failed", "not_captured"})
KNOWN_FILES = frozenset(FILE_HEADERS)
REQUIRED_DATA_FILES = frozenset({STUDENTS_FILE, CLASSES_FILE})


@dataclass(frozen=True)
class JackrabbitBundle:
    """Validated bundle payload with CSV contents indexed by contract filename."""

    format_version: int
    exporter_name: str
    exporter_version: str
    exported_at: str
    files: dict[str, str]
    row_counts: dict[str, int]
    warnings: tuple[str, ...]
    staging: Staging | None = None
    past_classes: dict[str, int] | None = None


def _validate_exported_at(value: object) -> str:
    exported_at = str(value or "").strip()
    if not exported_at:
        raise ValueError("The Jackrabbit export is missing exported_at metadata")
    try:
        parsed = datetime.fromisoformat(
            exported_at[:-1] + "+00:00" if exported_at.endswith("Z") else exported_at
        )
    except ValueError as exc:
        raise ValueError("The Jackrabbit export exported_at value is not a valid ISO-8601 timestamp") from exc
    if parsed.tzinfo is None:
        raise ValueError(
            "The Jackrabbit export exported_at value must include an ISO-8601 timezone"
        )
    return exported_at


def _validate_csv(filename: str, csv_text: str, *, version: int, require_rows: bool) -> int:
    if "\x00" in csv_text:
        raise ValueError(f"{filename} contains invalid null bytes")

    try:
        rows = csv.reader(io.StringIO(csv_text, newline=""), strict=True)
        header = next(rows, None)
        expected_header = list(FILE_HEADERS[filename])
        check_capture = filename == STUDENTS_FILE and version >= 2
        if check_capture:
            expected_header.extend(f"{field} Capture Status" for field in CAPTURE_FIELDS)
            if version == 4:
                expected_header.append(DISABILITIES_STATUS)
        if header != expected_header:
            raise ValueError(
                f"{filename} header does not match format version {version}; "
                f"expected {expected_header!r}"
            )

        row_count = 0
        for row_number, row in enumerate(rows, start=2):
            if len(row) != len(expected_header):
                raise ValueError(
                    f"{filename} row {row_number} has {len(row)} fields; "
                    f"expected {len(expected_header)}"
                )
            if check_capture:
                student = dict(zip(expected_header, row, strict=True))
                for field in CAPTURE_FIELDS:
                    status = student[f"{field} Capture Status"]
                    if status not in CAPTURE_STATUSES or (status == "captured") != bool(student[field].strip()):
                        raise ValueError(
                            f"{filename} row {row_number}: invalid or inconsistent {field} capture status. "
                            "Recapture student details and export again."
                        )
                if version == 4 and student[DISABILITIES_STATUS] not in CAPTURE_STATUSES:
                    raise ValueError(f"{filename} row {row_number}: invalid Disabilities capture status")
            if any(value.strip() for value in row):
                row_count += 1
    except csv.Error as exc:
        raise ValueError(f"{filename} is not valid CSV: {exc}") from exc

    if require_rows and row_count == 0:
        raise ValueError(f"{filename} has no data rows; students and classes are required")
    return row_count


def _is_id(value: str) -> bool:
    return value.isascii() and value.isdigit()


def _validate_past_classes(csv_text: str, students_csv: str) -> tuple[dict[str, int], list[str]]:
    """Check every row, so an unread swimmer can never pass as a new one."""
    name = PAST_CLASSES_FILE
    if "\x00" in csv_text:
        raise ValueError(f"{name} contains invalid null bytes")
    students = {row["Student ID"] for row in csv.DictReader(io.StringIO(students_csv, newline=""))}
    statuses: dict[str, str] = {}
    classes = unlinked = undated = 0
    try:
        rows = csv.reader(io.StringIO(csv_text, newline=""), strict=True)
        if next(rows, None) != list(PAST_CLASS_HEADERS):
            raise ValueError(f"{name} header does not match format version 4")
        for number, values in enumerate(rows, start=2):
            if len(values) != len(PAST_CLASS_HEADERS):
                raise ValueError(f"{name} row {number} has {len(values)} fields; expected {len(PAST_CLASS_HEADERS)}")
            row = dict(zip(PAST_CLASS_HEADERS, values, strict=True))
            swimmer, status = row["swimmer_id"], row["capture_status"]
            if swimmer not in students or not _is_id(swimmer):
                raise ValueError(f"{name} row {number}: the swimmer is not in this export")
            if status not in {"captured", "blank", "failed"} or (
                swimmer in statuses and (status != "captured" or statuses[swimmer] != "captured")
            ):
                raise ValueError(f"{name} row {number}: invalid or conflicting capture status")
            statuses[swimmer] = status
            if status != "captured":
                if any(values[2:]):
                    raise ValueError(f"{name} row {number}: a {status} row cannot describe a class")
                continue
            ids = row["instructor_ids"].split()
            if (
                not _is_id(row["class_id"])
                or row["instructor_status"] not in {"captured", "blank", "failed"}
                or bool(ids) != (row["instructor_status"] == "captured")
                or not all(map(_is_id, ids))
                or len(set(ids)) != len(ids)
            ):
                raise ValueError(f"{name} row {number}: invalid class or instructor IDs")
            classes += 1
            unlinked += row["instructor_status"] == "failed"
            undated += not all(_is_date(row[key]) for key in ("enroll_date", "drop_date", "class_start_date", "class_end_date"))
    except csv.Error as exc:
        raise ValueError(f"{name} is not valid CSV: {exc}") from exc

    found = list(statuses.values())
    summary = {
        "classes": classes,
        "swimmers_with_past_classes": found.count("captured"),
        "swimmers_without_past_classes": found.count("blank"),
        "swimmers_unread": found.count("failed"),
        "swimmers_not_captured": len(students - set(statuses)),
        "classes_without_instructor_ids": unlinked,
        "classes_without_dates": undated,
    }
    # Turning the classes into history reports what else it had to leave out.
    missing = summary["swimmers_not_captured"]
    warnings = [f"Swimmers with no past classes captured. Do not treat them as new: {missing}."] if missing else []
    return summary, warnings


def _is_date(value: str) -> bool:
    """Jackrabbit displays past-class dates as month/day/year."""
    try:
        datetime.strptime(value, "%m/%d/%Y")
    except ValueError:
        return False
    return True


def _unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return obj


def _metadata(raw, sidecar=False):
    if not raw or len(raw) > MAX_BUNDLE_BYTES:
        raise ValueError("The Jackrabbit export is empty or exceeds the 25 MB limit")
    try:
        payload = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_object)
    except (ValueError, RecursionError):
        raise ValueError("The selected file is not a valid Jackrabbit export bundle") from None
    if not isinstance(payload, dict) or payload.get("format") != (SIDECAR_FORMAT if sidecar else BUNDLE_FORMAT):
        raise ValueError("Unsupported Jackrabbit export format")
    version = payload.get("format_version")
    if type(version) is not int or version not in SUPPORTED_FORMAT_VERSIONS or (sidecar and version != 3):
        raise ValueError("Unsupported Jackrabbit export version")
    if version == 3:
        if set(payload) != {"format", "format_version", "exported_at", "exporter", "evidence",
                            "csv" if sidecar else "files"}:
            raise ValueError("Invalid Jackrabbit v3 export. Include evidence and the required metadata.")
    elif "evidence" in payload:
        raise ValueError("Evidence requires format version 3")
    _validate_exported_at(payload.get("exported_at"))
    exporter = payload.get("exporter")
    if not isinstance(exporter, dict) or exporter.get("name") != EXPORTER_NAME:
        raise ValueError("Unsupported exporter name")
    if set(exporter) != {"name", "version"} or not isinstance(exporter["version"], str) or not re.fullmatch(
        r"1\.[1-9][0-9]*\.(?:0|[1-9][0-9]*)", exporter["version"]
    ):
        raise ValueError("Unsupported exporter version. Use a stable release from 1.1.0 up to, excluding, 2.0.0.")
    return payload


def parse_jackrabbit_sidecar(filename: str, raw: bytes, companion: bytes) -> JackrabbitBundle:
    """Check the original bytes, including any BOM and line endings, before decoding."""
    from backend.jackrabbit_staging import stage_evidence

    payload = _metadata(companion, sidecar=True)
    if filename not in KNOWN_FILES or len(raw) > MAX_BUNDLE_BYTES or payload["csv"] != {
        "name": filename, "sha256": hashlib.sha256(raw).hexdigest()
    }:
        raise ValueError("The evidence companion does not match this CSV. Select the original pair.")
    try:
        files = {filename: raw.decode("utf-8-sig")}
    except UnicodeError:
        raise ValueError("Choose the original UTF-8 CSV.") from None
    count = _validate_csv(filename, files[filename], version=3, require_rows=filename in REQUIRED_DATA_FILES)
    stage = stage_evidence(payload["evidence"], files)
    return JackrabbitBundle(3, EXPORTER_NAME, payload["exporter"]["version"], payload["exported_at"],
                            files, {filename: count}, tuple(stage.warnings), stage)


def parse_jackrabbit_bundle(raw: bytes) -> JackrabbitBundle:
    """Decode and strictly validate one supported exporter bundle."""
    from backend.jackrabbit_staging import stage_evidence

    payload = _metadata(raw)
    version = payload["format_version"]
    exported_at = payload["exported_at"]
    exporter_name = payload["exporter"]["name"]
    exporter_version = payload["exporter"]["version"]
    files = payload.get("files")
    if not isinstance(files, dict):
        raise ValueError("The Jackrabbit export is missing its files object")
    supplied_files = set(files)
    expected_files = KNOWN_FILES | {PAST_CLASSES_FILE} if version == 4 else KNOWN_FILES
    missing_files = sorted(expected_files - supplied_files)
    unknown_files = sorted(supplied_files - expected_files)
    if missing_files or unknown_files:
        details = []
        if missing_files:
            details.append(f"missing {missing_files}")
        if unknown_files:
            details.append("unsupported filenames")
        raise ValueError(
            f"The Jackrabbit export files object must contain exactly the {len(expected_files)} "
            f"filenames of format version {version} ({'; '.join(details)})"
        )

    normalized_files: dict[str, str] = {}
    row_counts: dict[str, int] = {}
    warnings: list[str] = []
    for filename in FILE_HEADERS:
        value = files[filename]
        if not isinstance(value, str):
            raise ValueError(f"{filename} must contain CSV text")
        normalized_files[filename] = value
        row_counts[filename] = _validate_csv(
            filename,
            value,
            version=version,
            require_rows=filename in REQUIRED_DATA_FILES,
        )
        if not row_counts[filename] and filename == STAFF_FILE:
            warnings.append(
                "The staff payload is header-only; staff identities will be supplemented "
                "from numeric class instructor IDs where possible."
            )
        if not row_counts[filename] and filename == PAIRINGS_FILE:
            warnings.append(
                "The historical pairings payload is header-only; no history was imported."
            )

    past_classes = None
    if version == 4:
        text = files[PAST_CLASSES_FILE]
        if not isinstance(text, str):
            raise ValueError(f"{PAST_CLASSES_FILE} must contain CSV text")
        past_classes, past_warnings = _validate_past_classes(text, normalized_files[STUDENTS_FILE])
        normalized_files[PAST_CLASSES_FILE] = text
        row_counts[PAST_CLASSES_FILE] = past_classes["classes"]
        warnings.extend(past_warnings)

    stage = stage_evidence(payload["evidence"], normalized_files) if version == 3 else None
    if stage:
        warnings.extend(stage.warnings)
    return JackrabbitBundle(
        format_version=version,
        exporter_name=exporter_name,
        exporter_version=exporter_version,
        exported_at=exported_at,
        files=normalized_files,
        row_counts=row_counts,
        warnings=tuple(warnings),
        staging=stage,
        past_classes=past_classes,
    )
