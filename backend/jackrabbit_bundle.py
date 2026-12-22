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
SUPPORTED_FORMAT_VERSIONS = (1, 2, 3)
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
            if any(value.strip() for value in row):
                row_count += 1
    except csv.Error as exc:
        raise ValueError(f"{filename} is not valid CSV: {exc}") from exc

    if require_rows and row_count == 0:
        raise ValueError(f"{filename} has no data rows; students and classes are required")
    return row_count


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
    missing_files = sorted(KNOWN_FILES - supplied_files)
    unknown_files = sorted(supplied_files - KNOWN_FILES)
    if missing_files or unknown_files:
        details = []
        if missing_files:
            details.append(f"missing {missing_files}")
        if unknown_files:
            details.append("unsupported filenames")
        raise ValueError(
            "The Jackrabbit export files object must contain exactly the four "
            f"format-version-1 filenames ({'; '.join(details)})"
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
    )
