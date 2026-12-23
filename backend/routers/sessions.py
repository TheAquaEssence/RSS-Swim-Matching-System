
"""Session and historical-pairing routes with explicit dependencies."""
import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, NotRequired, TypedDict

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from backend import maintenance_contracts as wire
from backend.api_contracts import Success, operation
from backend.edit_versions import StaleEdit
from backend.history_reduction import HistoryConflict
from backend.request_validation import NonBlank, read_body

if TYPE_CHECKING:
    from backend.services.repository import SqliteRepository


class HistoricalPairings(TypedDict):
    session: NonBlank


class RenameSession(TypedDict):
    label: NonBlank
    version: NotRequired[NonBlank]


class PairingsImport(TypedDict):
    csv: NonBlank
    label: NotRequired[str]
    operator: NotRequired[str]


@dataclass(frozen=True)
class SessionsDependencies:
    NO_CACHE: dict[str, str]
    get_last_job_dir: Callable[[], str | Path | None]
    generate_historical_pairings: Callable[..., tuple[str, list[str]]]
    repository: "SqliteRepository"
    _operator_name: Callable[[Any], str | None]

    @property
    def _last_job_dir(self) -> str | Path | None:
        return self.get_last_job_dir()


def read_decisions(value) -> dict[str, str]:
    """Each choice names one conflict shown in the preview."""
    decisions = json.loads(str(value))
    if not isinstance(decisions, dict) or not set(map(str, decisions.values())) <= {"stored", "incoming", "confirm_verified"}:
        raise ValueError("Choose the stored or incoming value for each conflict.")
    return decisions


def create_sessions_router(deps: SessionsDependencies) -> APIRouter:
    """Return the sessions/pairings router."""
    router = APIRouter()

    # -- Historical pairings generator ------------------------------------

    @router.post("/api/generate_historical_pairings")
    async def api_generate_historical_pairings(request: Request):
        body = await read_body(request, HistoricalPairings)
        session_name = body["session"].strip()

        if deps._last_job_dir is None:
            return JSONResponse(
                {"error": "No completed job found. Run the solver first."},
                status_code=503,
                headers=deps.NO_CACHE,
            )

        classes_filled_path = Path(deps._last_job_dir) / "classes_filled.csv"
        if not classes_filled_path.exists():
            return JSONResponse(
                {"error": "classes_filled.csv not found in last job directory."},
                status_code=404,
                headers=deps.NO_CACHE,
            )

        try:
            csv_text = classes_filled_path.read_text(encoding="utf-8")
            result_csv, warnings = deps.generate_historical_pairings(csv_text, session=session_name)
        except Exception as e:
            return JSONResponse({"error": str(e)}, status_code=500, headers=deps.NO_CACHE)

        headers = dict(deps.NO_CACHE)
        headers["Content-Disposition"] = f'attachment; filename="historical_pairings_{session_name}.csv"'
        if warnings:
            headers["X-Import-Warnings"] = "; ".join(warnings)
        return Response(content=result_csv, media_type="text/csv", headers=headers)

    # -- Historical pairings DB --------------------------------------------

    @router.get("/api/historical_pairings", **operation("exportHistory", None, files=("text/csv",)))
    def api_get_historical_pairings():
        """Return accumulated historical pairings as a CSV attachment."""
        csv_text = deps.repository.load_historical_pairings_csv()
        hdrs = dict(deps.NO_CACHE)
        hdrs["Content-Disposition"] = 'attachment; filename="historical_pairings.csv"'
        return Response(content=csv_text, media_type="text/csv", headers=hdrs)

    @router.get("/api/sessions", **operation("listTerms", wire.SavedTerms))
    def api_list_sessions():
        """List all recorded sessions with pairing counts, newest first."""
        return JSONResponse({"ok": True, "sessions": deps.repository.list_sessions_with_counts()}, headers=deps.NO_CACHE)

    @router.patch("/api/sessions/{session_id}", **operation("renameTerm", Success, RenameSession))
    async def api_rename_session(session_id: int, request: Request):
        """Rename a session. Body: {"label": "New name"}."""
        body = await read_body(request, RenameSession)
        label = body["label"].strip()
        try:
            updated = deps.repository.rename_session(session_id, label, body.get("version"))
        except ValueError as e:
            return JSONResponse({"ok": False, "error": str(e)}, status_code=409, headers=deps.NO_CACHE)
        if updated is None:
            return JSONResponse({"ok": False, "error": "Session not found"}, status_code=404, headers=deps.NO_CACHE)
        return JSONResponse({"ok": True, "session": updated}, headers=deps.NO_CACHE)

    @router.delete("/api/sessions/{session_id}", **operation("deleteTerm", Success))
    def api_delete_session(session_id: int, version: str | None = None):
        """Delete a session and its pairings."""
        try:
            deleted = deps.repository.delete_session(session_id, version)
        except StaleEdit as e:
            return JSONResponse({"ok": False, "error": str(e)}, status_code=409, headers=deps.NO_CACHE)
        if not deleted:
            return JSONResponse({"ok": False, "error": "Session not found"}, status_code=404, headers=deps.NO_CACHE)
        return JSONResponse({"ok": True}, headers=deps.NO_CACHE)

    @router.post("/api/history/import", **operation(
        "importHistory", wire.HistoryUpdateResult, wire.HistoryUpload, multipart=True, diagnostics=True))
    async def import_counted_history(request: Request):
        """Store an explicitly chosen history CSV without selecting it for a run."""
        try:
            async with request.form() as form:
                upload = form.get("file")
                if not hasattr(upload, "read"):
                    raise ValueError("Choose a history CSV.")
                raw = await upload.read(16 * 1024 * 1024 + 1)
                if len(raw) > 16 * 1024 * 1024:
                    raise ValueError("Choose a history CSV no larger than 16 MiB.")
                decisions = form.get("decisions")
                result = deps.repository.import_history_csv(
                    raw.decode("utf-8-sig"), imported_by=deps._operator_name(form.get("operator")),
                    decisions=None if decisions is None else read_decisions(decisions),
                )
            return JSONResponse({"ok": True, **result}, headers=deps.NO_CACHE)
        except HistoryConflict as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=409, headers=deps.NO_CACHE)
        except UnicodeError:
            message = "Save the history CSV with UTF-8 encoding."
        except ValueError as exc:
            message = str(exc)
        except (OSError, sqlite3.Error):
            message = "Cannot store history. Check the database and try again."
        return JSONResponse({"ok": False, "error": message}, status_code=400, headers=deps.NO_CACHE)

    @router.post("/api/import_jackrabbit_pairings")
    async def api_import_jackrabbit_pairings(request: Request):
        """Accept a historical_pairings CSV (or Jackrabbit export) and persist to DB."""

        content_type = request.headers.get("content-type", "")
        if "multipart/form-data" in content_type:
            form = await request.form()
            uploaded = form.get("file")
            if uploaded is None:
                return JSONResponse({"ok": False, "error": "No file field in form"}, status_code=400, headers=deps.NO_CACHE)
            csv_text = (await uploaded.read()).decode("utf-8", errors="replace")
            operator = deps._operator_name(form.get("operator"))
        else:
            data = await read_body(request, PairingsImport)
            csv_text = data["csv"]
            operator = deps._operator_name(data.get("operator"))

        if not csv_text.strip():
            return JSONResponse({"ok": False, "error": "Empty CSV"}, status_code=400, headers=deps.NO_CACHE)

        try:
            result = deps.repository.import_jackrabbit_pairings_csv(csv_text, imported_by=operator)
        except ValueError as e:
            return JSONResponse({"ok": False, "error": str(e)}, status_code=400, headers=deps.NO_CACHE)
        except Exception as e:
            return JSONResponse({"ok": False, "error": str(e)}, status_code=500, headers=deps.NO_CACHE)

        return JSONResponse({"ok": True, **result}, headers=deps.NO_CACHE)

    return router
