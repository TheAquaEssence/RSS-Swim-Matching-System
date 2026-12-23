
"""Instructor routes with explicit database, settings, and import dependencies."""
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, Callable, NotRequired, TypedDict

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response
from pydantic import Field

from backend import maintenance_contracts as wire
from backend.api_contracts import operation
from backend.instructor_source_schema import retired_trait_ids
from core.reference_values import reference_label
from backend.edit_versions import StaleEdit
from backend.request_validation import InvalidRequest, NonBlank, RecordId, read_body
from backend.services.pool_readiness import pool_readiness
from backend.services.resource_provisioner import DEFAULT_RESOURCE_FILES

if TYPE_CHECKING:
    from backend.services.repository import SqliteRepository


# The panel sends integer checkboxes and can explicitly clear qualifications.
Checkbox = bool | Annotated[int, Field(ge=0, le=1)]


class EditableFields(TypedDict, total=False):
    first_name: str
    last_name: str
    primary_color_id: NonBlank | RecordId | None
    secondary_color_id: NonBlank | RecordId | None
    primary_style_id: NonBlank | RecordId | None
    secondary_style_id: NonBlank | RecordId | None
    is_team_captain: Checkbox
    can_teach_babies: Checkbox | None
    can_teach_adults: Checkbox | None
    can_teach_adapted: Checkbox | None


class InstructorEdit(EditableFields, total=False):
    operator: str
    updated_by: str
    # The saved state the operator edited. Omitted by older clients.
    expected_updated_at: str | None


class CsvPreview(TypedDict):
    csv: NonBlank


class AcceptedInstructor(TypedDict):
    instructor_id: NonBlank
    fields: NotRequired[Annotated[list[NonBlank], Field(min_length=1)]]


class ApplyImport(CsvPreview):
    accepted_ids: Annotated[list[NonBlank | AcceptedInstructor], Field(min_length=1)]
    operator: NotRequired[str]
    version: NotRequired[NonBlank]


class UndoImport(TypedDict, total=False):
    history_id: RecordId


class ImportPath(TypedDict):
    path: NonBlank


@dataclass(frozen=True)
class InstructorsDependencies:
    NO_CACHE: dict[str, str]
    APP_ROOT: Path
    _settings_lock: Any
    get_settings: Callable[[], dict]
    trait_options: Callable[[], tuple[list[dict], list[dict]]]
    xlsx_bytes_to_csv_text: Callable[[bytes], str]
    is_partner_instructors_csv: Callable[[str], bool]
    import_instructors: Callable[..., tuple[str, list[str]]]
    repository: "SqliteRepository"
    _operator_name: Callable[[Any], str | None]
    resolve_from_root: Callable[[str], Path]

    @property
    def settings(self) -> dict:
        return self.get_settings()


def create_instructors_router(deps: InstructorsDependencies) -> APIRouter:
    """Return the instructors router."""
    router = APIRouter()

    def _instructor_reference_maps() -> dict:
        """
        Reference data for human-readable instructor CSVs:
          color_names / style_names — id → name (for export)
          color_lookup / style_lookup — lowercase name → (id, canonical name) (for import)
        Values are None when the reference tables can't be loaded.
        """
        colors, styles = deps.trait_options()
        maps: dict[str, Any] = {"retired": retired_trait_ids(colors, styles)}
        for kind, options in (("color", colors), ("style", styles)):
            names = {o["id"]: reference_label(o, "name") for o in options}
            # Recognize exports made both before and after retirement.
            lookup = {
                o["name"].strip().lower(): (o["id"], o["name"])
                for o in options if o["name"].strip()
            }
            for item_id in maps["retired"][kind]:
                label = names[item_id]
                lookup.setdefault(label.strip().lower(), (item_id, label))
            maps[f"{kind}_names"] = names or None
            maps[f"{kind}_lookup"] = lookup or None
        return maps

    async def _read_instructors_csv_upload(request: Request) -> str:
        """Extract CSV text from a multipart upload ('file' field) or JSON body ('csv' field).

        Multipart uploads may be .csv text or an .xlsx/.xlsm workbook (detected by
        the zip magic bytes) — workbooks are converted to CSV text.
        """
        content_type = request.headers.get("content-type", "")
        if "multipart/form-data" in content_type:
            form = await request.form()
            uploaded = form.get("file")
            if uploaded is None:
                raise ValueError("No file field in form")
            raw = await uploaded.read()
            if raw[:4] == b"PK\x03\x04":  # zip container → Excel workbook
                try:
                    return deps.xlsx_bytes_to_csv_text(raw)
                except Exception:
                    raise ValueError("Could not read the Excel workbook — is it a valid .xlsx file?")
            return raw.decode("utf-8-sig", errors="replace")
        data = await read_body(request, CsvPreview)
        return data["csv"]

    def _convert_partner_instructors_if_needed(csv_text: str) -> tuple[str, list[str]]:
        """Auto-convert a partner ActiveStaff export to the internal format."""
        if deps.is_partner_instructors_csv(csv_text):
            return deps.import_instructors(csv_text)
        return csv_text, []

    @router.get("/api/instructors", **operation("listInstructors", wire.InstructorList))
    def api_list_instructors(needs_update: bool = False):
        """
        List all instructors from the DB.
        ?needs_update=true filters to only those missing profile data (profile_source != 0).
        """
        return JSONResponse({"ok": True, "instructors": deps.repository.list_instructors(needs_update_only=needs_update)}, headers=deps.NO_CACHE)

    @router.get("/api/instructors/export", **operation("exportInstructors", None, files=("text/csv",)))
    def api_export_instructors(needs_update: bool = False, q: str = ""):
        """
        Download instructors as a CSV in the solver-compatible format.
        ?needs_update=true and ?q=<name substring> mirror the Manage Instructors
        filters so the export matches what's on screen.
        Content is UTF-8 with BOM so Excel renders accented names correctly.
        """
        refs = _instructor_reference_maps()
        csv_text = deps.repository.export_instructors_csv(
            needs_update_only=needs_update,
            name_query=q,
            color_names=refs["color_names"],
            style_names=refs["style_names"],
        )
        filename = f"instructors_{time.strftime('%Y-%m-%d')}.csv"
        return Response(
            content="﻿" + csv_text,
            media_type="text/csv; charset=utf-8",
            headers={**deps.NO_CACHE, "Content-Disposition": f"attachment; filename={filename}"},
        )

    @router.get("/api/instructors/stats", **operation("instructorStats", wire.StaffingStats))
    def api_instructor_stats():
        """
        Staffing overview from the instructors DB: total/complete profile counts,
        capability counts, and primary/secondary distribution per personality
        color and style (with names resolved from the reference tables).
        """
        stats = deps.repository.instructor_stats()
        refs = _instructor_reference_maps()
        for key, names in (("colors", refs["color_names"]), ("styles", refs["style_names"])):
            for entry in stats[key]:
                if entry["id"] is None:
                    entry["name"] = None
                else:
                    entry["name"] = (names or {}).get(entry["id"], str(entry["id"]))
        return JSONResponse({"ok": True, **stats}, headers=deps.NO_CACHE)

    @router.get("/api/instructors/pool-readiness", **operation("poolReadiness", wire.PoolReadiness))
    def api_pool_readiness():
        with deps._settings_lock:
            settings = deps.settings
            selected = settings["last_selected_files"].get("instructors", "")
            default = settings["default_files"].get("instructors", "")
            using_db = bool(settings.get("use_db_instructors"))
        result = pool_readiness(
            selected=selected,
            using_db=using_db,
            demo_paths=(default, DEFAULT_RESOURCE_FILES["instructors"]),
            resolve=deps.resolve_from_root,
            repository=deps.repository,
            load_references=_instructor_reference_maps,
        )
        return JSONResponse(result, headers=deps.NO_CACHE)

    @router.get("/api/instructors/{instructor_id}")
    def api_get_instructor(instructor_id: str):
        """Get a single instructor by Jackrabbit Staff ID."""
        instructor = deps.repository.get_instructor(instructor_id)
        if instructor is None:
            return JSONResponse({"ok": False, "error": "Not found"}, status_code=404, headers=deps.NO_CACHE)
        return JSONResponse({"ok": True, "instructor": instructor}, headers=deps.NO_CACHE)

    @router.patch("/api/instructors/{instructor_id}", **operation("updateInstructor", wire.InstructorSaved, InstructorEdit))
    async def api_update_instructor(instructor_id: str, request: Request):
        """
        Update editable fields on an instructor.
        Accepts JSON body with any subset of editable fields:
          first_name, last_name,
          primary_color_id, secondary_color_id, primary_style_id, secondary_style_id,
          is_team_captain, can_teach_babies, can_teach_adults, can_teach_adapted
        A teaching qualification may be null, which means it is not set.
        profile_source and used_default_profile are recalculated automatically.
        """
        fields = await read_body(request, InstructorEdit)

        # 'operator' is attribution metadata, not an editable field
        operator = deps._operator_name(fields.pop("operator", None))
        fields.pop("updated_by", None)
        expected = {"expected": fields.pop("expected_updated_at")} if "expected_updated_at" in fields else {}
        try:
            updated = deps.repository.update_instructor(
                instructor_id, fields, updated_by=operator, retired=retired_trait_ids(*deps.trait_options()),
                **expected,
            )
        except StaleEdit as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=409, headers=deps.NO_CACHE)
        except ValueError as exc:
            raise InvalidRequest(str(exc)) from exc
        if updated is None:
            return JSONResponse({"ok": False, "error": "Instructor not found"}, status_code=404, headers=deps.NO_CACHE)
        return JSONResponse({"ok": True, "instructor": updated}, headers=deps.NO_CACHE)

    @router.post("/api/instructors/import/preview", **operation(
        "previewInstructorImport", wire.ProfileImport, wire.ProfileUpload, multipart=True))
    async def api_preview_instructors_import(request: Request):
        """
        Dry-run an instructors CSV import against the DB.
        Accepts multipart/form-data ('file') or JSON {"csv": "..."}.
        Partner ActiveStaff exports are auto-converted to the internal format.
        Returns a field-level diff plus the normalized CSV text to send back to
        /api/instructors/import/apply. Nothing is written to the DB.
        """

        try:
            csv_text = await _read_instructors_csv_upload(request)
        except ValueError as e:
            return JSONResponse({"ok": False, "error": str(e)}, status_code=400, headers=deps.NO_CACHE)
        if not csv_text.strip():
            return JSONResponse({"ok": False, "error": "Empty CSV"}, status_code=400, headers=deps.NO_CACHE)

        try:
            csv_text, convert_warnings = _convert_partner_instructors_if_needed(csv_text)
            refs = _instructor_reference_maps()
            preview = deps.repository.preview_instructors_import(
                csv_text,
                color_lookup=refs["color_lookup"],
                style_lookup=refs["style_lookup"],
            )
        except ValueError as e:
            return JSONResponse({"ok": False, "error": str(e)}, status_code=400, headers=deps.NO_CACHE)
        except Exception as e:
            return JSONResponse({"ok": False, "error": str(e)}, status_code=500, headers=deps.NO_CACHE)

        preview["warnings"] = convert_warnings + preview.get("warnings", [])
        return JSONResponse({"ok": True, "csv": csv_text, **preview}, headers=deps.NO_CACHE)

    @router.post("/api/instructors/import/apply", **operation(
        "applyInstructorImport", wire.ProfileImportResult, ApplyImport))
    async def api_apply_instructors_import(request: Request):
        """
        Apply a previously previewed instructors import.
        Accepts JSON {"csv": "...", "accepted_ids": [...]} where each entry is
        either an instructor_id string (take the full CSV row) or
        {"instructor_id": "...", "fields": ["last_name", ...]} (take only those
        fields, keeping the rest of the DB row). Everything else is untouched.
        """
        body = await read_body(request, ApplyImport)
        csv_text = body["csv"]
        accepted_ids = body["accepted_ids"]
        editable = EditableFields.__optional_keys__
        for entry in accepted_ids:
            if isinstance(entry, dict) and set(entry.get("fields", [])) - editable:
                raise InvalidRequest("Use only editable instructor fields in 'accepted_ids'")

        try:
            refs = _instructor_reference_maps()
            result = deps.repository.apply_instructors_import(
                csv_text,
                accepted_ids,
                color_lookup=refs["color_lookup"],
                style_lookup=refs["style_lookup"],
                imported_by=deps._operator_name(body.get("operator")),
                retired=refs["retired"],
                expected=body.get("version"),
            )
        except StaleEdit as e:
            return JSONResponse({"ok": False, "error": str(e)}, status_code=409, headers=deps.NO_CACHE)
        except ValueError as e:
            return JSONResponse({"ok": False, "error": str(e)}, status_code=400, headers=deps.NO_CACHE)
        except Exception as e:
            return JSONResponse({"ok": False, "error": str(e)}, status_code=500, headers=deps.NO_CACHE)

        return JSONResponse({"ok": True, **result}, headers=deps.NO_CACHE)

    @router.get("/api/instructors/import/last", **operation("lastInstructorImport", wire.LastProfileImport))
    def api_last_instructor_import():
        """Return the most recent undoable instructor import, or null."""
        return JSONResponse({"ok": True, "last_import": deps.repository.last_instructor_import()}, headers=deps.NO_CACHE)

    @router.post("/api/instructors/import/undo", **operation("undoInstructorImport", wire.ProfileUndo, UndoImport))
    async def api_undo_instructors_import(request: Request):
        """
        Revert an instructor import (default: the most recent one).
        Accepts JSON {} or {"history_id": n}. Created rows are deleted, changed
        rows restored to their pre-import state. One-shot — consumes the history entry.
        """
        body = await read_body(request, UndoImport)
        history_id = body.get("history_id")

        try:
            result = deps.repository.undo_instructors_import(history_id)
        except ValueError as e:
            return JSONResponse({"ok": False, "error": str(e)}, status_code=400, headers=deps.NO_CACHE)
        except Exception:
            return JSONResponse({"ok": False, "error": "Could not undo instructor import"}, status_code=500, headers=deps.NO_CACHE)

        return JSONResponse({"ok": True, **result}, headers=deps.NO_CACHE)

    @router.post("/api/instructors/import")
    async def api_import_instructors(request: Request):
        """
        Import (or re-import) instructors from the enriched CSV.
        Accepts JSON: {"path": "data/source/instructors.csv"}
        Uses UPSERT — safe to call multiple times; source=0 rows in the DB are
        overwritten only if the CSV also has them at source=0.
        """
        body = await read_body(request, ImportPath)
        raw_path = body["path"]
        if "\x00" in raw_path:
            raise InvalidRequest("Invalid 'path'")

        csv_path = deps.resolve_from_root(raw_path)
        if not csv_path.is_relative_to(deps.APP_ROOT):
            return JSONResponse({"ok": False, "error": "Path outside workspace"}, status_code=400, headers=deps.NO_CACHE)
        if not csv_path.exists():
            return JSONResponse({"ok": False, "error": f"File not found: {raw_path}"}, status_code=404, headers=deps.NO_CACHE)

        try:
            count = deps.repository.import_instructors_csv(csv_path, retired=retired_trait_ids(*deps.trait_options()))
        except ValueError as e:
            return JSONResponse({"ok": False, "error": str(e)}, status_code=400, headers=deps.NO_CACHE)
        except Exception as e:
            return JSONResponse({"ok": False, "error": str(e)}, status_code=500, headers=deps.NO_CACHE)

        return JSONResponse({"ok": True, "imported": count}, headers=deps.NO_CACHE)

    return router
