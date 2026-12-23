"""Local swimmer assessment storage. Files are read for one request and never kept."""

import csv
import json
import sqlite3
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import NotRequired, TypedDict
from zipfile import BadZipFile

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import TypeAdapter, ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from backend import assessment_store as store
from backend import maintenance_contracts as wire
from backend.api_contracts import operation
from backend.edit_versions import StaleEdit, digest, require_current
from backend.request_validation import NonBlank, RecordId, read_body
from backend.services.assessments import WRITES, read_roster, reconcile
from backend.services.review_actions import personality_types
from backend.services.source_readiness import selected_path, synthetic_source
from backend.spreadsheet_import import read_tabular_file_text
from core.age import parse_day
from core.swimmer_types import is_non_response_swimmer_type

MAX_BYTES = 5 * 1024 * 1024


class Decision(TypedDict):
    link: NotRequired[str]
    use: NotRequired[str]


class Manual(TypedDict):
    swimmer_type_id: NonBlank
    assessment_date: str
    # The version the operator saw. Null means none was saved. Omitted by older clients.
    expected_assessment_id: NotRequired[RecordId | None]


class Restore(TypedDict):
    assessment_id: RecordId
    expected_assessment_id: NotRequired[RecordId | None]


class Delete(TypedDict):
    confirm: str


def _expected(swimmer_id, body):
    return {swimmer_id: body["expected_assessment_id"]} if "expected_assessment_id" in body else None


def create_assessments_router(services, resolve) -> APIRouter:
    router = APIRouter(prefix="/api/assessments")
    state = services.state
    headers = {"Cache-Control": "no-store"}

    def error(message, status=400):
        return JSONResponse({"error": message}, status_code=status, headers=headers)

    def types():
        with state.settings_lock:
            settings = {"last_selected_files": dict(state.settings["last_selected_files"]),
                        "default_files": dict(state.settings.get("default_files", {}))}
        selected = resolve(selected_path(settings, "swimmer_types"))
        settings["last_selected_files"]["swimmer_types"] = str(selected)
        return {row["id"].strip(): row["name"].strip() for row in personality_types(settings)}

    def roster():
        """Use the current slot import, then the swimmers selected for a single slot."""
        path = state.student_roster
        if path is None or not path.is_file():
            with state.settings_lock:
                selected = selected_path(state.settings, "swimmers")
            path = resolve(selected) if selected else None
        if path is None or not path.is_file() or synthetic_source(path):
            return {}
        return read_roster(read_tabular_file_text(path))

    def listing():
        known, names = roster(), types()
        return dict(
            types=[dict(id=tid, name=name) for tid, name in names.items() if not is_non_response_swimmer_type(tid, names)],
            swimmers=len(known), assessed=sum(sid in known for sid in store.active()),
            assessments=[dict(row, name=known.get(sid, {}).get("name", ""), type_name=names.get(row["swimmer_type_id"], ""),
                              current=sid in known) for sid, row in sorted(store.latest().items())])

    def respond(action):
        try:
            return action()
        except StaleEdit as exc:
            return error(str(exc), 409)
        except (ValueError, csv.Error) as exc:
            return error(str(exc))
        except (OSError, sqlite3.Error):
            return error("Cannot read or save local assessments. Check local storage.", 409)

    @router.get("", **operation("listAssessments", wire.Assessments))
    def current():
        return respond(lambda: JSONResponse(listing(), headers=headers))

    @router.post("/import", **operation(
        "importAssessments", wire.AssessmentImport, wire.AssessmentUpload, multipart=True, diagnostics=True))
    async def import_file(request: Request):
        """Preview a file, or save the same reconciled result when apply is set."""
        async with request.form(max_files=1, max_fields=3) as form:
            upload = form.get("file")
            if not isinstance(upload, UploadFile) or not upload.filename:
                return error("Select an assessment file.")
            suffix = Path(upload.filename).suffix.lower()
            data = await upload.read(MAX_BYTES + 1)
            decisions, apply = str(form.get("decisions", "{}")), form.get("apply") == "1"
            expected = form.get("version")
        if not data or len(data) > MAX_BYTES or suffix not in (".csv", ".xlsx"):
            return error("Choose a nonempty CSV or XLSX file up to 5 MB.")
        try:
            chosen = TypeAdapter(dict[str, Decision]).validate_python(json.loads(decisions), strict=True, extra="forbid")
        except (ValueError, ValidationError, RecursionError):
            return error("Check the choices for this file.")

        def work():
            with TemporaryDirectory(dir=services.paths.app_data_root) as temp:
                path = Path(temp) / f"assessments{suffix}"
                path.write_bytes(data)
                try:
                    text = read_tabular_file_text(path)
                except (BadZipFile, ET.ParseError, KeyError, IndexError):
                    raise ValueError("This workbook could not be read. Save it again as CSV or XLSX.") from None
            saved, names = store.latest(), types()
            known = roster()
            version = digest([known, saved, names])
            if apply and expected is not None:
                require_current(str(expected), version)
            outcomes, entries = reconcile(text, known, saved, names, chosen)
            if apply and entries:
                current = {e["swimmer_id"]: saved.get(e["swimmer_id"], {}).get("assessment_id") for e in entries}
                store.save(entries, expected=current)
            for item in outcomes:
                for key in ("incoming", "saved"):
                    if key in item:
                        item[key] = names.get(item[key], item[key])
            return JSONResponse(dict(outcomes=outcomes, saving=len(entries), applied=apply, version=version,
                                     lines=sum(o["status"] in WRITES for o in outcomes)), headers=headers)
        return await run_in_threadpool(respond, work)

    @router.get("/{swimmer_id}", **operation("assessmentVersions", wire.AssessmentVersions))
    def history(swimmer_id: str):
        def work():
            names = types()
            return JSONResponse(dict(swimmer_id=swimmer_id, versions=[
                dict(row, type_name=names.get(row["swimmer_type_id"], "")) for row in store.versions(swimmer_id)]),
                headers=headers)
        return respond(work)

    @router.post("/{swimmer_id}", **operation("saveAssessment", wire.Assessments, Manual))
    async def update(swimmer_id: str, request: Request):
        body = await read_body(request, Manual)

        def work():
            names = types()
            day = parse_day(body["assessment_date"]) if body["assessment_date"] else None
            if swimmer_id not in roster() and swimmer_id not in store.latest():
                raise ValueError("Use the exact Student ID of a current swimmer.")
            if body["swimmer_type_id"] not in names or is_non_response_swimmer_type(body["swimmer_type_id"], names):
                raise ValueError("Choose an assessed swimmer type. Remove the assessment to use Unknown.")
            if body["assessment_date"] and (day is None or day > date.today()):
                raise ValueError("Check the assessment date.")
            store.save([dict(swimmer_id=swimmer_id, swimmer_type_id=body["swimmer_type_id"],
                             assessment_date=day.isoformat() if day else "", origin="manual")],
                       expected=_expected(swimmer_id, body))
            return JSONResponse(listing(), headers=headers)
        return await run_in_threadpool(respond, work)

    @router.post("/{swimmer_id}/restore", **operation("restoreAssessment", wire.Assessments, Restore))
    async def restore(swimmer_id: str, request: Request):
        body = await read_body(request, Restore)

        def work():
            if not store.restore(swimmer_id, body["assessment_id"], expected=_expected(swimmer_id, body)):
                return error("Version not found.", 404)
            return JSONResponse(listing(), headers=headers)
        return await run_in_threadpool(respond, work)

    @router.post("/{swimmer_id}/deactivate", **operation("deactivateAssessment", wire.Assessments))
    def deactivate(swimmer_id: str, assessment_id: int | None = None):
        def work():
            if not store.deactivate(swimmer_id, assessment_id):
                return error("No active assessment.", 404)
            return JSONResponse(listing(), headers=headers)
        return respond(work)

    @router.delete("/{swimmer_id}", **operation("deleteAssessment", wire.Assessments, Delete))
    async def delete(swimmer_id: str, request: Request):
        body = await read_body(request, Delete)

        def work():
            if body["confirm"] != swimmer_id:
                raise ValueError("Type the exact Student ID to delete this assessment and its history.")
            if not store.delete(swimmer_id):
                return error("No saved assessment.", 404)
            return JSONResponse(listing(), headers=headers)
        return await run_in_threadpool(respond, work)

    return router
