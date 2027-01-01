"""Single-step import route for Jackrabbit Exporter bundles."""

from __future__ import annotations

import csv
import io
import shutil
import sqlite3
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from backend import request_notes
from backend.history_reduction import history_csv, link_problems, numbered_rows
from backend.past_classes import SAVED_NAME, merge_past_classes
from backend.jackrabbit_roster import build_fixed_roster
from backend.jackrabbit_staging import new_import_directory

from backend.jackrabbit_bundle import (
    CLASSES_FILE,
    EXPECTED_BUNDLE_FILENAME,
    MAX_BUNDLE_BYTES,
    PAIRINGS_FILE,
    PAST_CLASSES_FILE,
    STAFF_FILE,
    STUDENTS_FILE,
    parse_jackrabbit_bundle,
)


def _require_converted_rows(filename: str, csv_text: str) -> None:
    """Reject a required payload when conversion produced only its header."""

    reader = csv.reader(io.StringIO(csv_text, newline=""), strict=True)
    next(reader, None)
    if not any(any(value.strip() for value in row) for row in reader):
        raise ValueError(
            f"{filename} did not contain any usable records after conversion; "
            "review its required IDs and fields"
        )


def _supplement_staff_from_classes(
    staff_csv: str,
    classes_csv: str,
) -> tuple[str, list[str], int]:
    """Add identity-only staff rows for numeric class instructor xIDs."""

    staff_reader = csv.DictReader(io.StringIO(staff_csv, newline=""))
    staff_rows = list(staff_reader)
    known_ids = {
        str(row.get("Staff ID", "")).strip()
        for row in staff_rows
        if str(row.get("Staff ID", "")).strip()
    }
    warnings: list[str] = []
    supplemented = 0

    for row_number, row in enumerate(
        csv.DictReader(io.StringIO(classes_csv, newline="")),
        start=2,
    ):
        class_id = str(row.get("Class ID", "")).strip()
        instructor_id = str(row.get("instructor_id", "")).strip()
        instructor_name = " ".join(str(row.get("Instructors", "")).split())
        if not instructor_id:
            warnings.append(
                f"Class row {row_number} ({class_id or 'missing Class ID'}) has no "
                "instructor_id; its staff identity could not be linked."
            )
            continue
        if not instructor_id.isascii() or not instructor_id.isdigit():
            warnings.append(
                f"Class row {row_number} has non-numeric instructor_id "
                f"{instructor_id!r}; staff supplementation requires a numeric xID."
            )
            continue
        if instructor_id in known_ids:
            continue
        staff_rows.append(
            {
                "Staff ID": instructor_id,
                "Name": instructor_name,
                "Status": "",
                "Position": "",
                "Instructor": "",
            }
        )
        known_ids.add(instructor_id)
        supplemented += 1
        warnings.append(
            f"Staff ID {instructor_id} was supplemented from class {class_id or '(blank)'} "
            "with identity fields only; status, position, and matcher-owned profile "
            "attributes remain blank and require review."
        )

    output = io.StringIO(newline="")
    writer = csv.DictWriter(
        output,
        fieldnames=["Staff ID", "Name", "Status", "Position", "Instructor"],
        lineterminator="\n",
    )
    writer.writeheader()
    writer.writerows(staff_rows)
    return output.getvalue(), warnings, supplemented


@dataclass(frozen=True)
class JackrabbitImportDependencies:
    no_cache_headers: dict[str, str]
    app_data_root: Path
    settings_lock: Any
    get_settings: Callable[[], dict]
    validate_settings: Callable[[dict], None]
    save_settings: Callable[[dict], None]
    retired_traits: Callable[[], dict[str, set[str]]]
    import_classes: Callable[..., tuple[str, list[str]]]
    import_students: Callable[..., tuple[str, list[str]]]
    import_instructors: Callable[..., tuple[str, list[str]]]
    repository: Any
    operator_name: Callable[[Any], str | None]
    keep_notes: Callable[[dict], None] = lambda notes: None


def create_jackrabbit_import_router(deps: JackrabbitImportDependencies) -> APIRouter:
    router = APIRouter()

    @router.post("/api/jackrabbit/import")
    async def import_jackrabbit_export(request: Request):
        staged = None
        try:
            form = await request.form()
            uploaded = form.get("file")
            if uploaded is None or not hasattr(uploaded, "read"):
                return JSONResponse(
                    {"ok": False, "error": "Choose an Aqua Essence Jackrabbit export file."},
                    status_code=400,
                    headers=deps.no_cache_headers,
                )
            uploaded_name = str(getattr(uploaded, "filename", "") or "").strip()
            if uploaded_name != EXPECTED_BUNDLE_FILENAME:
                return JSONResponse(
                    {
                        "ok": False,
                        "error": (
                            f"Choose {EXPECTED_BUNDLE_FILENAME}; received "
                            f"{uploaded_name or '(unnamed file)'}."
                        ),
                    },
                    status_code=400,
                    headers=deps.no_cache_headers,
                )
            bundle = parse_jackrabbit_bundle(await uploaded.read(MAX_BUNDLE_BYTES + 1))
            operator = deps.operator_name(form.get("operator"))

            stage = bundle.staging
            classes_csv, class_warnings = deps.import_classes(
                bundle.files[CLASSES_FILE], held=stage.held if stage else None,
            )
            swimmers_csv, swimmer_warnings = deps.import_students(
                bundle.files[STUDENTS_FILE], verified_capture_statuses=bundle.format_version >= 2,
                **(bundle.staging.import_options if bundle.staging else {}),
            )
            if stage and not next(csv.DictReader(io.StringIO(classes_csv)), None):
                # Every class is held outside a verified slot. Never replace working inputs.
                staged = new_import_directory(deps.app_data_root)
                stage.save(staged)
                staged = None
                return JSONResponse({"ok": True, "review_only": True, "format_version": 3,
                                     "retry_summary": stage.summary, "warnings": list(bundle.warnings) + class_warnings + swimmer_warnings,
                                     "held_classes": len(stage.unready)}, headers=deps.no_cache_headers)
            _require_converted_rows(CLASSES_FILE, classes_csv)
            _require_converted_rows(STUDENTS_FILE, swimmers_csv)
            roster = build_fixed_roster(classes_csv, bundle.files[PAIRINGS_FILE], held=stage.unready if stage else None)
            classes_csv = roster.classes_csv
            supplemented_staff_csv, supplementation_warnings, supplemented_count = (
                _supplement_staff_from_classes(
                    bundle.files[STAFF_FILE],
                    bundle.files[CLASSES_FILE],
                )
            )
            instructors_csv, instructor_warnings = deps.import_instructors(supplemented_staff_csv)

            import_dir = new_import_directory(deps.app_data_root)
            staged = import_dir
            if stage:
                stage.save(import_dir)
            classes_path = import_dir / "classes.csv"
            swimmers_path = import_dir / "swimmers.csv"
            instructors_path = import_dir / "instructors.csv"
            classes_path.write_text(classes_csv, encoding="utf-8", newline="")
            swimmers_path.write_text(swimmers_csv, encoding="utf-8", newline="")
            instructors_path.write_text(instructors_csv, encoding="utf-8", newline="")
            past_notes: list[str] = []
            if bundle.past_classes is not None:
                # Each run on this roster reads it as estimated history. It never enters SQLite.
                past_notes = merge_past_classes(history_csv([]), bundle.files[PAST_CLASSES_FILE])[1]
                (import_dir / SAVED_NAME).write_text(
                    bundle.files[PAST_CLASSES_FILE], encoding="utf-8", newline="")

            retired = deps.retired_traits()
            with deps.settings_lock:
                settings = deps.get_settings()
                candidate = deepcopy(settings)
                candidate["last_selected_files"].update(
                    classes=str(classes_path), swimmers=str(swimmers_path),
                    # Archived links stay reviewable. They are not a one-run history file.
                    instructors=str(instructors_path), historical_pairings="",
                )
                candidate["use_db_instructors"] = True
                deps.validate_settings(candidate)
                with deps.repository.bundle_transaction(settings, candidate, deps.save_settings) as connection:
                    preview = deps.repository.preview_instructors_import(instructors_csv)
                    instructor_result = deps.repository.apply_instructors_import(
                        instructors_csv, [str(row["instructor_id"]) for row in preview.get("new", [])],
                        imported_by=operator, connection=connection, retired=retired,
                    )
                    pairing_result = {"imported": 0, "skipped": 0, "sessions": []}
                    if bundle.row_counts.get(PAIRINGS_FILE, 0):
                        pairing_result = deps.repository.import_jackrabbit_pairings_csv(
                            roster.history_csv, imported_by=operator, connection=connection,
                        )
                    candidate["deselected_session_ids"] = [
                        row["id"] for row in deps.repository.list_sessions_with_counts(connection=connection)
                    ]
                staged = None
                settings.update(candidate)
            deps.keep_notes(request_notes.read(bundle))

            warnings = (
                list(bundle.warnings)
                + past_notes
                + class_warnings
                + roster.warnings
                + swimmer_warnings
                + supplementation_warnings
                + instructor_warnings
            )
            skipped_pairings = int(pairing_result.get("skipped", 0))
            # Staging can drop active rows, so number the rows of the original file.
            invalid_links, problems = link_problems(
                enumerate(stage.links, 2) if stage else numbered_rows(bundle.files[PAIRINGS_FILE]))
            warnings.extend(problems)
            if repeated := skipped_pairings - invalid_links:
                warnings.append(
                    f"Archived rows that repeat a relationship already saved or listed in this file: {repeated}. "
                    "Different class links are kept."
                )
            return JSONResponse(
                {
                    "ok": True,
                    "format_version": bundle.format_version,
                    "retry_summary": stage.summary if stage else None,
                    "exporter_version": bundle.exporter_version,
                    "row_counts": bundle.row_counts,
                    "past_classes": bundle.past_classes,
                    "roster_counts": roster.counts,
                    "instructors_added": instructor_result.get("created", 0),
                    "existing_instructors_preserved": preview.get("unchanged", 0)
                    + len(preview.get("changed", [])),
                    "staff_supplemented_from_classes": supplemented_count,
                    "pairings_imported": pairing_result.get("imported", 0),
                    "pairings_skipped": skipped_pairings,
                    "sessions": pairing_result.get("sessions", []),
                    "warnings": warnings,
                },
                headers=deps.no_cache_headers,
            )
        except ValueError as exc:
            return JSONResponse(
                {"ok": False, "error": str(exc)},
                status_code=400,
                headers=deps.no_cache_headers,
            )
        except (OSError, sqlite3.Error):
            return JSONResponse(
                {"ok": False, "error": "Could not save the import. Check storage and retry the same bundle."},
                status_code=500,
                headers=deps.no_cache_headers,
            )
        finally:
            if staged is not None:
                shutil.rmtree(staged, ignore_errors=True)

    return router
