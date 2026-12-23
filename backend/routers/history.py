"""Preview saved-history updates and review one run's relationships. Reading a file never stores it."""

import csv
import sqlite3
from typing import Literal, NotRequired, TypedDict

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.datastructures import UploadFile

from backend import api_contracts as api
from backend import import_contracts as imports
from backend.history_reduction import HistoryConflict, excluded_rows, history_csv
from backend.request_validation import RecordId, read_body
from backend.routers.sessions import read_decisions
from backend.services.run_history import Edit, coverage, merge_edits, relationships
from backend.services.source_readiness import read_source_text, selected_path, synthetic_source

MAX_BYTES = 16 * 1024 * 1024


class Scope(TypedDict):
    history_source: Literal["csv", "database", "none"]
    selected_session_ids: NotRequired[list[RecordId] | None]
    history_edits: NotRequired[list[Edit]]


def create_history_router(services, resolve) -> APIRouter:
    router = APIRouter(prefix="/api/history")
    state = services.state
    headers = {"Cache-Control": "no-store"}

    def error(message, status=400):
        return JSONResponse({"ok": False, "error": message}, status_code=status, headers=headers)

    def selected(key):
        with state.settings_lock:
            settings = {k: dict(state.settings.get(k, {})) for k in ("last_selected_files", "default_files")}
        value = selected_path(settings, key)
        return resolve(value) if value else None

    @router.post("/preview", **api.operation(
        "previewHistory", imports.HistoryPreview, imports.HistoryUpload, multipart=True, diagnostics=True))
    async def preview(request: Request):
        """Compare a chosen file, or the CSV selected for this run, with saved history."""
        try:
            async with request.form() as form:
                upload = form.get("file")
                decisions = read_decisions(form.get("decisions", "{}"))
                if isinstance(upload, UploadFile):
                    raw = await upload.read(MAX_BYTES + 1)
                    if len(raw) > MAX_BYTES:
                        raise ValueError("Choose a history CSV no larger than 16 MiB.")
                    text = raw.decode("utf-8-sig")
                else:
                    path = selected("historical_pairings")
                    if path is None:
                        raise ValueError("Choose a history CSV.")
                    text = read_source_text(path, "historical pairings")
            outcomes = services.repository.preview_history_csv(text, decisions)
        except UnicodeError:
            return error("Save the history CSV with UTF-8 encoding.")
        except (ValueError, csv.Error) as exc:
            return error(str(exc))
        except (OSError, sqlite3.Error):
            return error("Cannot read history. Check the file and database, then try again.")
        return JSONResponse({"ok": True, "outcomes": outcomes, "notices": excluded_rows(text),
                             "csv": text if not isinstance(upload, UploadFile) else ""},
                            headers=headers)

    @router.post("/relationships", **api.operation("runRelationships", api.Relationships, Scope, diagnostics=True))
    async def review(request: Request):
        """List what the selected roster's swimmers would use in the next single-slot run."""
        body = await read_body(request, Scope)
        source = body["history_source"]
        try:
            swimmers_path = selected("swimmers")
            if swimmers_path is None:
                return error("Select a swimmers file first.")
            rows = csv.DictReader(read_source_text(swimmers_path, "swimmers").splitlines())
            swimmers = {row["swimmer_id"].strip() for row in rows if row.get("swimmer_id")}
            sessions: list = []
            text = history_csv([])
            if source == "csv":
                path = selected("historical_pairings")
                if path is None:
                    return error("Choose a history CSV.")
                text = read_source_text(path, "historical pairings")
            elif source == "database":
                classes = selected("classes")
                if classes and synthetic_source(classes):
                    return error("Use the matching demo CSV or no history for a demo roster.")
                text, sessions = services.repository.history_snapshot(body.get("selected_session_ids"))
            edits = merge_edits([], body.get("history_edits", []))
            listed = relationships(text, swimmers, edits)
        except HistoryConflict as exc:
            return error(str(exc), 409)
        except (ValueError, csv.Error) as exc:
            return error(str(exc))
        except (OSError, sqlite3.Error):
            return error("Cannot read history. Refresh the terms and try again.")
        return JSONResponse(dict(ok=True, rows=listed, edits=edits,
                                 summary=coverage(source, sessions, listed, swimmers, 1)), headers=headers)

    return router
