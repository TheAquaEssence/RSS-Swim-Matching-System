
"""Settings and file-selection routes with explicit host dependencies."""
import json
import shutil
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, NotRequired, TypedDict

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend import api_contracts as api
from backend import maintenance_contracts as wire
from backend.jackrabbit_standalone import stage_companion
from backend.request_validation import Purpose, RecordId, read_body
from backend.services.source_readiness import source_readiness

if TYPE_CHECKING:
    from backend.services.repository import SqliteRepository


class DatabaseToggle(TypedDict):
    enabled: bool


class DeselectedSessions(TypedDict):
    ids: list[RecordId]


class FileSelection(Purpose):
    selected_path: NotRequired[str]
    require_evidence: NotRequired[bool]


@dataclass(frozen=True)
class SettingsFilesDependencies:
    NO_CACHE: dict[str, str]
    _settings_lock: Any
    get_settings: Callable[[], dict]
    validate_and_fixup: Callable[[dict], None]
    save_settings: Callable[[dict], None]
    repository: "SqliteRepository"
    _sanitize_session_id_list: Callable[[Any], list[int]]
    pick_csv_file_win32: Callable[[], str]
    resolve_from_root: Callable[[str], Path]
    app_data_root: Path

    @property
    def settings(self) -> dict:
        return self.get_settings()


def create_settings_files_router(deps: SettingsFilesDependencies) -> APIRouter:
    """Return the settings/files router."""
    router = APIRouter()

    # -- Settings --------------------------------------------------------

    @router.get("/api/settings", **api.operation("settings", api.Settings))
    def get_settings():
        with deps._settings_lock:
            response_payload = json.loads(json.dumps(deps.settings))
        deps.validate_and_fixup(response_payload)
        response_payload["source_readiness"] = source_readiness(
            response_payload, deps.resolve_from_root, deps.repository, deps.app_data_root,
        )
        return JSONResponse(response_payload, headers=deps.NO_CACHE)

    @router.post("/api/settings/use_db_instructors", **api.operation(
        "useSavedInstructors", wire.InstructorSource, DatabaseToggle, diagnostics=True))
    async def save_use_db_instructors(request: Request):
        """Toggle whether the solver reads instructors from the app database."""
        body = await read_body(request, DatabaseToggle)
        enabled = body["enabled"]

        instructor_count = deps.repository.count_instructors()
        if enabled and instructor_count == 0:
            return JSONResponse(
                {"ok": False, "error": "The database has no instructors yet — import a CSV first."},
                status_code=400, headers=deps.NO_CACHE,
            )

        with deps._settings_lock:
            deps.settings["use_db_instructors"] = enabled
            deps.validate_and_fixup(deps.settings)
            deps.save_settings(deps.settings)
        return JSONResponse(
            {"ok": True, "use_db_instructors": enabled, "instructor_count": instructor_count},
            headers=deps.NO_CACHE,
        )

    @router.post("/api/settings/deselected_session_ids")
    async def save_deselected_session_ids(request: Request):
        """Save legacy preferences. Only explicit run IDs select database history."""
        body = await read_body(request, DeselectedSessions)
        ids = deps._sanitize_session_id_list(body["ids"])

        with deps._settings_lock:
            deps.settings["deselected_session_ids"] = ids
            deps.validate_and_fixup(deps.settings)
            deps.save_settings(deps.settings)
        return JSONResponse({"ok": True, "deselected_session_ids": ids}, headers=deps.NO_CACHE)

    # -- File picker -----------------------------------------------------

    def save_file_selection(purpose: str, path: str, *, deselect_saved_history: bool = False) -> None:
        settings = deepcopy(deps.settings)
        selected = settings["last_selected_files"]
        selected[purpose] = path
        if purpose == "classes":
            selected["historical_pairings"] = ""
            if deselect_saved_history:
                settings["deselected_session_ids"] = [
                    session["id"] for session in deps.repository.list_sessions_with_counts()
                ]
        deps.validate_and_fixup(settings)
        deps.save_settings(settings)
        deps.settings.update(settings)

    @router.post("/api/pick_file", **api.operation("pickFile", api.FileSelected | api.Cancelled, FileSelection, diagnostics=True))
    async def pick_file(request: Request):
        body = await read_body(request, FileSelection)
        purpose = body["purpose"]
        with deps._settings_lock:
            if not purpose or purpose not in deps.settings["last_selected_files"]:
                return JSONResponse({"ok": False, "error": "Invalid purpose"}, status_code=400, headers=deps.NO_CACHE)
        selected_path = body.get("selected_path")
        if selected_path is not None:
            if not selected_path or "\x00" in selected_path or len(selected_path) > 32767:
                return JSONResponse(
                    {"ok": False, "error": "Invalid selected file"}, status_code=400, headers=deps.NO_CACHE
                )
            candidate = Path(selected_path)
            allowed_extensions = (
                {".csv", ".xlsx", ".xlsm"}
                if purpose in {"classes", "swimmers", "instructors"}
                else {".csv"}
            )
            if (
                not candidate.is_absolute()
                or candidate.suffix.lower() not in allowed_extensions
                or not candidate.is_file()
            ):
                return JSONResponse(
                    {"ok": False, "error": "Invalid selected file"}, status_code=400, headers=deps.NO_CACHE
                )
            picked = str(candidate.resolve())
        else:
            picked = deps.pick_csv_file_win32()
        if not picked:
            return JSONResponse({"ok": False, "cancelled": True}, headers=deps.NO_CACHE)
        snapshot = None
        try:
            snapshot = stage_companion(Path(picked), purpose, deps.app_data_root, body.get("require_evidence", False))
            response = {"ok": True}
            if snapshot:
                path, stage = snapshot
                response.update(retry_summary=stage.summary, warnings=stage.warnings)
                if path is None:
                    snapshot = None
                    return JSONResponse({**response, "review_only": True}, headers=deps.NO_CACHE)
                picked = str(path)
            with deps._settings_lock:
                save_file_selection(purpose, picked, deselect_saved_history=True)
            snapshot = None
            return JSONResponse(response, headers=deps.NO_CACHE)
        except (OSError, ValueError) as exc:
            error = str(exc) if isinstance(exc, ValueError) else "Could not read or stage this CSV and companion."
            return JSONResponse({"ok": False, "error": error}, status_code=400, headers=deps.NO_CACHE)
        finally:
            if snapshot:
                shutil.rmtree(snapshot[0].parent, ignore_errors=True)

    @router.post("/api/reset_file", **api.operation("resetFile", api.Success, Purpose))
    async def reset_file(request: Request):
        body = await read_body(request, Purpose)
        purpose = body["purpose"]
        with deps._settings_lock:
            if not purpose or purpose not in deps.settings["last_selected_files"]:
                return JSONResponse({"ok": False, "error": "Invalid purpose"}, status_code=400, headers=deps.NO_CACHE)
            save_file_selection(purpose, deps.settings["default_files"][purpose])
        return JSONResponse({"ok": True}, headers=deps.NO_CACHE)

    @router.post("/api/clear_file", **api.operation("clearFile", api.Success, Purpose))
    async def clear_file(request: Request):
        body = await read_body(request, Purpose)
        purpose = body["purpose"]
        with deps._settings_lock:
            if not purpose or purpose not in deps.settings["last_selected_files"]:
                return JSONResponse({"ok": False, "error": "Invalid purpose"}, status_code=400, headers=deps.NO_CACHE)
            save_file_selection(purpose, "")
        return JSONResponse({"ok": True}, headers=deps.NO_CACHE)

    return router
