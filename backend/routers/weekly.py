"""One private weekly workspace per application. Publish progress between slots."""

import csv
import io
import json
import re
import secrets
import sqlite3
import shutil
import threading
from copy import deepcopy
from dataclasses import replace
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal, NotRequired, TypedDict

from fastapi import APIRouter, BackgroundTasks, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from backend import assessment_store
from backend import api_contracts as api
from backend import import_contracts as imports
from backend import review_contracts as reviewed
from backend.history_reduction import history_csv, history_records
from backend.jackrabbit_bundle import MAX_BUNDLE_BYTES
from backend.services import import_adjustments, import_summary, review_actions, review_evidence, review_reports, run_history, single_review
from backend.services.booking_review import staff_names
from backend.services.generation_service import GenerationService
from backend.request_validation import read_body
from backend.services.instructor_pool import prepare_instructor_pool, read_instructor_pool, available_for_slot
from backend.services.slot_review import Confirmation, Selection, describe_slots, release_selection, review_selection
from backend.services.source_readiness import instructor_reference_paths, selected_path
from backend.services.weekly_matching import SUMMARY_FIELDS, generate_slot, prepare_week, slot_folder
from core.reference_snapshot import REFERENCE_KEYS
from solvers.python_cpsat.engine.partial_roster import instructor_trait_ids, instructor_trait_names


class SaveHistory(TypedDict):
    version: str
    selected: list[list[str]]
    decisions: dict[str, Literal["stored", "incoming", "confirm_verified"]]
    operator: NotRequired[str]


def create_weekly_router(services, create_service, rate_limit, retired_traits=lambda: None) -> APIRouter:
    router = APIRouter(prefix="/api/weekly")
    state = services.state
    jobs = services.paths.jobs_dir
    lock = threading.Lock()
    stop = threading.Event()
    current: dict = {}
    standalone: dict = {}
    headers = {"Cache-Control": "no-store"}

    def error(message, status=400):
        return JSONResponse({"error": message}, status_code=status, headers=headers)

    def inputs_match(batch):
        report = batch["report"]
        profiles = services.repository.export_instructors_solver_csv() if report["saved"] else None
        return review_actions.fingerprint(batch["root"], report["slots"], profiles) == batch.get("inputs")

    def recover():
        # Restore only reviewed outputs. A fresh preview is needed to run again
        # after restarting the host. Never use a stored file path as an input.
        try:
            name = (jobs / "latest_week.txt").read_text(encoding="ascii")
            if not re.fullmatch(r"job_[0-9a-f]{32}", name):
                return
            root = jobs / name
            path = root / "week.json"
            if path.resolve() != jobs.resolve() / name / "week.json":
                return
            report = json.loads(path.read_text(encoding="utf-8"))
            if report.get("shared"):
                report["readonly"] = True
                report["monday"] = "selection"
                report.pop("revision", None)
            else:
                date.fromisoformat(report["monday"])
            if report["id"] != name:
                return
            for i, slot in enumerate(report["slots"]):
                if report.get("shared"):
                    report["can_undo"] = False
                    if slot["index"] != i or type(slot["index"]) is not int:
                        return
                elif "index" in slot or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", slot["date"]):
                    return
                if not report.get("shared") and not re.fullmatch(r"[0-9]{2}:[0-9]{2}", slot["start"]):
                    return
                if slot["status"] == "ready":
                    slot["status"] = "review"
                    slot["messages"].append("Interrupted. Preview the inputs again to match this slot.")
            report.pop("active", None)
            report["phase"] = "finished"
            stored = dict(root=root, report=report, inputs=report.pop("input_digests", None))
            if report.get("shared") and not inputs_match(stored):
                return
            current.update(stored)
            state.student_roster = root / "students.csv"
        except (OSError, ValueError, KeyError, TypeError, RecursionError, sqlite3.Error):
            return

    def saved_assessments():
        """Freeze the confirmed assessments in this import. Later changes need a new preview."""
        with state.settings_lock:
            settings = deepcopy(state.settings)
        path = create_service().deps.resolve_from_root(selected_path(settings, "swimmer_types"))
        settings["last_selected_files"]["swimmer_types"] = str(path)
        known = {row["id"] for row in review_actions.personality_types(settings)}
        return {sid: row for sid, row in assessment_store.active().items() if row["swimmer_type_id"] in known}

    def response():
        return JSONResponse(current.get("report", {}), headers=headers)

    def booked(slots):
        return {sid for slot in slots for ids in slot.get("membership", {}).values() for sid in ids}

    def history_rows(batch):
        """This run's relationships for its booked swimmers, before and after staff edits."""
        root, report = batch["root"], batch["report"]
        links = root / "links.csv"
        text = batch["staged"][0].get("history", b"").decode("utf-8-sig") or history_csv([])
        return run_history.relationships(
            text, booked(report["slots"]), batch["adjustments"].get("history", []),
            links.read_text(encoding="utf-8") if links.exists() else "")

    def stage(inputs, monday, choice, saved, source, ids, adjustments=None, sessions=None):
        # Restaging keeps the history chosen first. Later database changes need a new preview.
        if source == "database" and sessions is None:
            try:
                text, sessions = services.repository.history_snapshot(ids)
            except (OSError, sqlite3.Error) as exc:
                raise ValueError("Cannot read the history database. Refresh sessions.") from exc
            inputs["history"] = text.encode("utf-8")
            ids = [session["id"] for session in sessions] if ids is None else ids
        sessions = sessions or []
        edits = (adjustments or {}).get("history", [])
        root = jobs / f"job_{secrets.token_hex(16)}"
        root.mkdir(mode=0o700, parents=True)
        try:
            with TemporaryDirectory(dir=root) as temp:
                paths = {}
                for name, data in inputs.items():
                    paths[name] = Path(temp) / (name + ".csv")
                    paths[name].write_bytes(data)
                if edits:
                    paths["history"] = Path(temp) / "history.csv"
                    original = inputs.get("history", b"").decode("utf-8-sig")
                    paths["history"].write_text(run_history.apply_edits(original or history_csv([]), edits),
                                                encoding="utf-8", newline="")
                pool = []
                profiles = services.repository.export_instructors_solver_csv() if saved else None
                notices = []
                staff_review: list = []
                summary: list = []
                if monday is None:
                    pool = sorted(iid for iid, row in read_instructor_pool(paths["profiles"], notices).items()
                                  if available_for_slot(row))
                    if not pool:
                        raise ValueError("Supply at least one available instructor.")
                    resolved = Path(temp) / "resolved.csv"
                    with state.settings_lock:
                        chosen = deepcopy(state.settings)
                    traits = instructor_trait_ids(
                        *instructor_reference_paths(chosen, create_service().deps.resolve_from_root))
                    trait_names = instructor_trait_names(
                        *instructor_reference_paths(chosen, create_service().deps.resolve_from_root))
                    staff_review = prepare_instructor_pool(
                        paths["profiles"], resolved, notices, profiles, traits, (adjustments or {}).get("profiles"))
                    resolved_rows = read_instructor_pool(resolved, notices)
                    with resolved.open("w", encoding="utf-8", newline="") as stream:
                        writer = csv.DictWriter(stream, fieldnames=list(resolved_rows[pool[0]]))
                        writer.writeheader()
                        writer.writerows(resolved_rows[iid] for iid in pool)
                    paths["profiles"] = resolved
                elif saved:
                    paths["profiles"] = Path(temp) / "profiles.csv"
                    paths["profiles"].write_text(profiles, encoding="utf-8", newline="")
                slots, warnings = prepare_week(paths["bundle"], paths.get("availability"), paths["profiles"],
                                               monday, root, paths.get("history"),
                                               adjustments, summary, saved_assessments())
                warnings.extend(notices)
                if monday is None:
                    describe_slots(root, slots)
            with state.settings_lock:
                settings = deepcopy(state.settings)
                resolve = create_service().deps.resolve_from_root
                for key in REFERENCE_KEYS:
                    if value := selected_path(settings, key):
                        reference = resolve(value)
                        dest = root / (key + (".csv" if monday is None else reference.suffix))
                        shutil.copyfile(reference, dest)
                        settings["last_selected_files"][key] = str(dest)
            report = dict(id=root.name, pool=pool, shared=monday is None, monday=monday.isoformat() if monday else "selection", choice=choice, slots=slots,
                          history="history" in inputs or bool(edits), history_source=source, selected_session_ids=ids, saved=saved, warnings=warnings, phase="preview")
            if monday is None:
                report["import_summary"] = summary
                report["version"] = secrets.token_hex(16)
                report["types"] = review_actions.personality_types(settings)
                for conflict in (c for item in staff_review for c in item["conflicts"]):
                    names = trait_names.get(conflict["field"].split("_")[1], {})
                    conflict["labels"] = [names.get(conflict[key], conflict[key]) for key in ("stored", "incoming")]
                report["staff_review"] = [item for item in staff_review if item["instructor_id"] in pool]
                report["staff"] = staff_names(resolved_rows[iid] for iid in pool)
            if source == "database":
                settings["weekly_session_ids"] = ids
            digests = review_actions.fingerprint(root, slots, profiles) if monday is None else None
            batch = dict(root=root, report=report, settings=settings, profiles=profiles, sessions=sessions, inputs=digests,
                         # Private and in memory only. Lets staff confirm a source value and stage again.
                         staged=(inputs, choice, saved, source, ids), adjustments=adjustments or {})
            if monday is None:
                report["history_edits"] = edits
                report["history_summary"] = run_history.coverage(
                    source, sessions, history_rows(batch), booked(slots), sum("membership" in s for s in slots))
            elif not history_records(inputs.get("history", b"").decode("utf-8-sig") or history_csv([])):
                warnings.append("No teaching history available. Continuity matching is unavailable.")
            return batch
        except Exception:
            shutil.rmtree(root, ignore_errors=True)
            raise

    @router.post("/preview", **api.operation("previewWeek", api.Workspace | api.DatedWeek, api.WeeklyUpload, multipart=True, diagnostics=True))
    async def preview(request: Request):
        try:
            async with request.form(max_files=4, max_fields=8) as form:
                monday = None if form.get("mode") == "shared" else date.fromisoformat(str(form.get("monday")))
                choice = str(form.get("choice"))
                if choice not in ("keep", "reassign"):
                    return error("Choose Keep or Reassign for the week.")
                saved = form.get("profileSource") == "saved"
                inputs = {}
                for name in ("bundle", "availability", "profiles", "history"):
                    if (monday is None and name == "availability") or (monday and saved and name == "profiles"):
                        continue
                    upload = form.get(name)
                    if name == "history" and not getattr(upload, "filename", ""):
                        continue
                    if not isinstance(upload, UploadFile) or not upload.filename:
                        return error(f"Select a {name} file.")
                    data = await upload.read(MAX_BUNDLE_BYTES + 1)
                    if not data or len(data) > MAX_BUNDLE_BYTES:
                        return error(f"Choose a nonempty {name} file up to 25 MB.")
                    inputs[name] = data
                source = str(form.get("history_source", "csv" if "history" in inputs else "database"))
                ids: list[int] | None = []
                if source == "database":
                    ids = None  # Every stored term unless staff narrow it.
                    if "selected_session_ids" in form:
                        ids = json.loads(str(form.get("selected_session_ids")))
                        if (not isinstance(ids, list) or not ids or
                                any(type(i) is not int or not 0 < i < 2**63 for i in ids)
                                or len(ids) != len(set(ids))):
                            return error("Choose distinct database sessions.")
                        ids.sort()
                if source not in ("csv", "database", "none") or (source == "csv") != ("history" in inputs):
                    return error("Choose exactly one history source.")
            batch = await run_in_threadpool(stage, inputs, monday, choice, saved, source, ids)
        except (ValueError, csv.Error) as exc:
            return error(str(exc))
        except OSError:
            return error("Could not prepare the week. Check local storage.", 500)
        with lock:
            if current.get("report", {}).get("phase") in ("running", "stopping"):
                shutil.rmtree(batch["root"], ignore_errors=True)
                return error("Wait for the current week to finish.", 409)
            if current.get("report", {}).get("phase") == "preview" and not any(s["exported"] for s in current["report"]["slots"]):
                shutil.rmtree(current["root"], ignore_errors=True)
            current.clear()
            current.update(batch)
            state.student_roster = current["root"] / "students.csv"
            return response()

    @router.get("", **api.operation("weekStatus", api.Workspace | api.DatedWeek | api.NoWorkspace))
    def status():
        with lock:
            if not current:
                recover()
            return response()

    def process():
        root, report = current["root"], current["report"]
        try:
            review_actions.checkpoint(current, report)
            pointer = jobs / "latest_week.tmp"
            pointer.write_text(root.name, encoding="ascii")
            pointer.replace(jobs / "latest_week.txt")
            service = GenerationService(replace(create_service().deps, jobs_dir=root,
                                                set_last_job_dir=lambda path: None))
            if report.get("history_source") == "database":
                def frozen_history(ids):
                    if ids != report["selected_session_ids"]:
                        raise ValueError("The selected history sessions changed. Preview again.")
                    return (root / "history.csv").read_text(encoding="utf-8"), current["sessions"]

                service = GenerationService(replace(service.deps, db_history_snapshot=frozen_history))
            for index, slot in enumerate(report["slots"]):
                if slot["status"] != "ready":
                    continue
                with lock:
                    if stop.is_set():
                        break
                    report["active"] = index
                try:
                    choice = slot.get("choices", report["choice"])
                    if any("history" in edits for edits in slot.get("corrections", {}).values()):
                        result = generate_slot(service, current["settings"], root, slot, choice,
                                               review_history=review_actions.history_for(root, slot))
                    else:
                        result = generate_slot(service, current["settings"], root, slot, choice)
                except (ValueError, OSError, csv.Error):
                    result = dict(slot, status="review", messages=["Slot failed. Check inputs and retry."])
                with lock:
                    report["slots"][index] = result
                    if "results" in result:
                        # An earlier correction undo may not erase a subsequently generated slot.
                        current["undo"] = review_actions.remaining_undo(current.get("undo", []), {index})
                        # Promote only the inputs confirmed before this run. Never re-baseline retained slots.
                        current["inputs"][str(index)] = current["fingerprint"][str(index)]
                        report["can_undo"] = bool(current["undo"])
                review_actions.checkpoint(current, report)
        except Exception:
            with lock:
                report["error"] = "Weekly processing stopped. Check local storage and resume the remaining slots."
        finally:
            with lock:
                if report.get("shared"):
                    report["version"] = secrets.token_hex(16)
                report.pop("active", None)
                pending = any(row["status"] == "ready" for row in report["slots"])
                report["phase"] = "paused" if pending else "finished"
                state.finish_generation()

    @router.post("/{batch_id}/choices", **api.operation("reviewChoices", api.Workspace, Selection, diagnostics=True))
    async def choices(batch_id: str, request: Request):
        body = await read_body(request, Selection)
        return await run_in_threadpool(review, batch_id, body)

    def review(batch_id, body):
        with lock:
            report = current.get("report", {})
            if (report.get("id") != batch_id or not report.get("shared") or report.get("readonly")
                    or report["phase"] not in ("preview", "paused", "finished")):
                return error("Preview the current inputs again.", 409)
            if "version" in body and body["version"] != report["version"]:
                return error("Results changed. Refresh the review.", 409)
            if any(str(i) in body["slots"] and s.get("results") for i, s in enumerate(report["slots"])):
                return error("Use review actions to regenerate existing results.", 409)
            current.pop("pending", None)
            report.pop("revision", None)
            slots = deepcopy(report["slots"])
            if not body["slots"]:
                return release(slots)
            try:
                if not inputs_match(current):
                    return error("Inputs changed. Preview the import again.", 409)
                refs = instructor_reference_paths(current["settings"], create_service().deps.resolve_from_root)
                totals = review_selection(current["root"], slots, body["slots"], refs)
                report.update(slots=slots, totals=totals, phase="preview", version=secrets.token_hex(16))
                current["fingerprint"] = review_actions.fingerprint(
                    current["root"], slots, current["profiles"], preview=True
                )
                report["revision"] = secrets.token_hex(16)
            except (ValueError, csv.Error) as exc:
                return error(str(exc))
            except (OSError, sqlite3.Error):
                return error("Check local storage and preview again.", 409)
            return response()

    def release(slots):
        """Clear the selection without running it. Completed results return to review."""
        release_selection(slots)
        report = dict(current["report"], slots=slots, version=secrets.token_hex(16),
                      phase="finished" if any(s.get("results") for s in slots) else "preview")
        report.pop("totals", None)
        if report["phase"] == "finished":
            try:
                review_actions.checkpoint(current, report)
            except OSError:
                return error("Check local storage and try again.", 409)
        current["report"] = report
        current.pop("fingerprint", None)
        return response()

    @router.post("/{batch_id}/adjust", **api.operation("adjustImport", api.Workspace, import_adjustments.Adjustment, diagnostics=True))
    async def adjust(batch_id: str, request: Request):
        body = await read_body(request, import_adjustments.Adjustment)
        return await run_in_threadpool(restage, batch_id, body)

    def save_profile_choices(review, choices):
        """Write filled blanks and the file values staff chose. The normal import undo restores them."""
        updates = import_adjustments.profile_updates(review, choices)
        if not updates:
            raise ValueError("Nothing to save. Choose a file value first.")
        services.repository.save_profile_fields(updates, retired=retired_traits())

    def restage(batch_id, body):
        with lock:
            report = current.get("report", {})
            if (report.get("id") != batch_id or not report.get("shared") or report.get("readonly")
                    or report["phase"] not in ("preview", "paused", "finished")):
                return error("Preview the current inputs again.", 409)
            if body["version"] != report["version"]:
                return error("Results changed. Refresh the review.", 409)
            try:
                if not inputs_match(current):
                    return error("Inputs changed. Preview the import again.", 409)
                merged = import_adjustments.merge(current["adjustments"], body, report.get("staff_review", ()),
                                                  booked(report["slots"]))
                if lessons := body.get("lessons"):
                    shown = {s["lesson"] for s in report["slots"] if s.get("lesson")}
                    if not set(lessons) <= shown:
                        raise ValueError("Choose a booking awaiting RSS confirmation in this import.")
                inputs, choice, saved, source, ids = current["staged"]
                if body.get("save_profiles"):
                    if not saved:
                        raise ValueError("Turn on saved profiles to update them.")
                    save_profile_choices(report["staff_review"], merged["profiles"])
                fresh = stage(dict(inputs), None, choice, saved, source, ids, merged, current["sessions"])
                try:
                    import_adjustments.carry_over(current, fresh)
                    review_actions.checkpoint(fresh, fresh["report"])
                except Exception:
                    shutil.rmtree(fresh["root"], ignore_errors=True)
                    raise
            except (ValueError, csv.Error) as exc:
                return error(str(exc))
            except (OSError, sqlite3.Error):
                return error("Check local storage and preview again.", 409)
            if any(s["exported"] for s in fresh["report"]["slots"]):
                pointer = jobs / "latest_week.tmp"
                pointer.write_text(fresh["root"].name, encoding="ascii")
                pointer.replace(jobs / "latest_week.txt")
            old = current["root"]
            current.clear()
            current.update(fresh)
            state.student_roster = current["root"] / "students.csv"
            shutil.rmtree(old, ignore_errors=True)
            return response()

    @router.get("/{batch_id}/history", **api.operation("weekHistory", api.Relationships))
    def run_relationships(batch_id: str):
        with lock:
            batch = workspace(batch_id)
            if batch.get("report", {}).get("id") != batch_id or "staged" not in batch or not batch["report"].get("shared"):
                return error("Preview the current inputs again.", 409)
            return JSONResponse(dict(rows=history_rows(batch), summary=batch["report"]["history_summary"]),
                                headers=headers)

    @router.get("/{batch_id}/import-summary", **api.operation("importSummary", imports.ReconciledSummary))
    def import_decisions(batch_id: str):
        """Group recoveries, exclusions, open fields and confirmed changes. Fixed text and IDs only."""
        with lock:
            batch = workspace(batch_id)
            report = batch.get("report", {})
            if report.get("id") != batch_id or not report.get("shared"):
                return error("Refresh the current review.", 409)
            try:
                found = import_summary.groups(batch["root"], report, batch.get("adjustments", {}))
                retry = import_summary.retry_result(batch["root"])
            except (ValueError, KeyError, OSError, csv.Error):
                return error("Could not summarize this import. Preview it again.", 409)
            return JSONResponse({"groups": found, "counts": import_summary.booking_counts(report["slots"]), "retry": retry},
                                headers=headers)

    @router.get("/{batch_id}/review-evidence", **api.operation("reviewEvidence", reviewed.ReviewEvidence))
    def booking_evidence(batch_id: str, version: str):
        """Explain results from the inputs they used. Changes nothing, also while other slots are matching."""
        with lock:
            batch = workspace(batch_id)
            report = batch.get("report", {})
            if report.get("id") != batch_id or not report.get("shared") or report.get("version") != version:
                return error("Results changed. Refresh the review.", 409)
            try:
                slots = [slot for slot in report["slots"] if "results" in slot]
                digests = review_actions.fingerprint(batch["root"], slots)
                if any(batch["inputs"].get(key) != value for key, value in digests.items()):
                    return error("Inputs changed. Preview the import again.", 409)
                found = review_evidence.evidence(batch["root"], report, services.repository.list_instructors())
            except (ValueError, KeyError, OSError, csv.Error, sqlite3.Error):
                return error("Could not read the evidence for these bookings.", 409)
            return JSONResponse(found, headers=headers)

    @router.get("/{batch_id}/alternatives", **api.operation("reviewAlternatives", reviewed.InstructorOptions))
    def booking_alternatives(batch_id: str, version: str, slot: int, booking: str):
        """List who could teach one booking instead. Changes nothing."""
        with lock:
            batch = workspace(batch_id)
            report = batch.get("report", {})
            if (report.get("id") != batch_id or not report.get("shared") or report.get("readonly")
                    or report.get("version") != version):
                return error("Results changed. Refresh the review.", 409)
            if not 0 <= slot < len(report["slots"]) or booking not in report["slots"][slot].get("results", {}):
                return error("Choose a current booking.")
            try:
                if not inputs_match(batch):
                    return error("Inputs changed. Preview the import again.", 409)
                refs = instructor_reference_paths(batch["settings"], create_service().deps.resolve_from_root)
                found = review_actions.alternatives(batch["root"], report["slots"][slot], booking, report["pool"], refs)
            except (ValueError, KeyError, OSError, csv.Error, sqlite3.Error):
                return error("Could not check the instructors for this booking.", 409)
            return JSONResponse(dict(version=version, slot=slot, booking=booking, instructors=found), headers=headers)

    def correction_text(batch):
        report = batch["report"]
        text = run_history.corrections(report.get("history_edits", []), report["slots"])
        return text if history_records(text) else ""

    @router.get("/{batch_id}/history-corrections", **api.operation("historyCorrections", api.Corrections))
    def history_corrections(batch_id: str):
        """Summarize staff corrections to past teaching. Never lists an assignment."""
        with lock:
            batch = workspace(batch_id)
            if batch.get("report", {}).get("id") != batch_id or not batch["report"].get("shared"):
                return error("Refresh the current review.", 409)
            try:
                text = correction_text(batch)
                outcomes = services.repository.preview_history_csv(text) if text else []
            except (ValueError, OSError, sqlite3.Error):
                return error("Cannot read saved history. Check the corrections and try again.", 409)
            return JSONResponse({"outcomes": outcomes}, headers=headers)

    @router.post("/{batch_id}/history-corrections", **api.operation("saveHistoryCorrections", api.Corrections, SaveHistory))
    async def save_history_corrections(batch_id: str, request: Request):
        body = await read_body(request, SaveHistory)
        return await run_in_threadpool(store_corrections, batch_id, body)

    def store_corrections(batch_id, body):
        with lock:
            batch = workspace(batch_id)
            report = batch.get("report", {})
            if report.get("id") != batch_id or not report.get("shared") or body["version"] != report.get("version"):
                return error("Results changed. Refresh the review.", 409)
            try:
                text = run_history.select_rows(correction_text(batch), body["selected"])
                services.repository.import_history_csv(
                    text, imported_by=body.get("operator") or None, decisions=body["decisions"], origin="staff")
                outcomes = services.repository.preview_history_csv(correction_text(batch))
            except (ValueError, csv.Error) as exc:
                return error(str(exc))
            except (OSError, sqlite3.Error):
                return error("Could not save history. Nothing was changed.", 409)
            return JSONResponse({"outcomes": outcomes}, headers=headers)

    @router.post("/{batch_id}/run", **api.operation("runWeek", api.Workspace | api.DatedWeek, Confirmation, required=False, diagnostics=True))
    async def run(batch_id: str, tasks: BackgroundTasks, request: Request):
        body = dict(await read_body(request, Confirmation)) if await request.body() else {}
        return await run_in_threadpool(begin, batch_id, tasks, body)

    def begin(batch_id, tasks, body):
        with lock:
            report = current.get("report", {})
            if report.get("id") != batch_id or report["phase"] not in ("preview", "paused"):
                return error("Preview the inputs again.", 409)
            if report.get("shared"):
                if (not body.get("confirmed") or body.get("revision") != report.get("revision")
                        or report["totals"]["blocked"]):
                    return error("Review choices, resolve blocked Keeps and confirm the pool.", 409)
                try:
                    if not inputs_match(current) or review_actions.fingerprint(
                        current["root"], report["slots"], current["profiles"], preview=True
                    ) != current["fingerprint"]:
                        return error("Profiles or inputs changed. Preview again.", 409)
                except (OSError, ValueError, sqlite3.Error):
                    return error("Inputs changed. Preview again.", 409)
            if not any(s["status"] == "ready" for s in report["slots"]):
                return error("No slots are ready. Review the input files.")
            allowed, delay = state.try_begin_generation(rate_limit)
            if not allowed:
                return error(f"Generation is busy. Try again in {delay} seconds.", 429)
            report.pop("revision", None)
            stop.clear()
            report.pop("error", None)
            report["phase"] = "running"
            tasks.add_task(process)
            return response()

    @router.post("/{batch_id}/pause", **api.operation("pauseWeek", api.Workspace | api.DatedWeek | api.NoWorkspace))
    def pause(batch_id: str):
        with lock:
            report = current.get("report", {})
            if report.get("id") == batch_id and report["phase"] == "running":
                stop.set()
                report["phase"] = "stopping"
            return response()

    @router.post("/from-run/{job_id}", **api.operation("reviewRun", api.Workspace))
    def from_run(job_id: str):
        with lock:
            job = Path(state.last_job_dir or "")
            if (not re.fullmatch(r"job_[0-9a-f]{32}", job_id) or job.resolve() != jobs.resolve() / job_id
                    or job.name != job_id):
                return error("Review the latest generated result.", 409)
            if standalone.get("report", {}).get("source_job") != job_id:
                root = jobs / f"job_{secrets.token_hex(16)}"
                root.mkdir(mode=0o700)
                try:
                    with state.settings_lock:
                        settings = deepcopy(state.settings)
                    batch = single_review.from_job(job, root, settings)
                except (ValueError, OSError, KeyError, IndexError, TypeError, csv.Error):
                    shutil.rmtree(root, ignore_errors=True)
                    return error("Could not verify the original run. Generate again.", 409)
                standalone.clear()
                standalone.update(batch)
            return JSONResponse(standalone["report"], headers=headers)

    def workspace(batch_id):
        return standalone if standalone.get("report", {}).get("id") == batch_id else current

    @router.post("/{batch_id}/review", **api.operation("proposeReview", api.Proposal, review_actions.Action, diagnostics=True))
    async def propose(batch_id: str, request: Request):
        body = await read_body(request, review_actions.Action)
        return await run_in_threadpool(change, batch_id, body, False)

    @router.post("/{batch_id}/confirm", **api.operation("confirmReview", api.Workspace, review_actions.Confirm, diagnostics=True))
    async def confirm(batch_id: str, request: Request):
        body = await read_body(request, review_actions.Confirm)
        return await run_in_threadpool(change, batch_id, body, True)

    def change(batch_id, body, confirming):
        with lock:
            current = workspace(batch_id)
            report = current.get("report", {})
            if (report.get("id") != batch_id or not report.get("shared") or report.get("readonly")
                    or report["phase"] != "finished"
                    or (report.get("source_job") and report["source_job"] != Path(state.last_job_dir or "").name)):
                return error("Finish generating the current selection first.", 409)
            pending = current.get("pending")
            if confirming:
                if not pending or pending[0]["token"] != body["token"]:
                    return error("Preview expired. Review the latest results.", 409)
                current.pop("pending")
                if not body["apply"]:
                    return JSONResponse(report, headers=headers)
            elif body["version"] != report.get("version"):
                return error("Results changed. Refresh the review.", 409)
            running = body.get("action") in ("manual", "regenerate", "unlock")
            if running:
                allowed, delay = state.try_begin_generation(rate_limit)
                if not allowed:
                    return error(f"Generation is busy. Try again in {delay} seconds.", 429)
            try:
                if not inputs_match(current):
                    return error("Inputs changed. Preview the import again.", 409)
                if confirming:
                    if pending[0]["action"] == "export":
                        current["export"] = (report["version"], pending[0]["token"],
                                             {s["index"]: set(s["affected"]) for s in pending[0]["slots"]})
                        return JSONResponse(report, headers=headers)
                    review_actions.confirm(current, pending, create_service().deps)
                    return JSONResponse(current["report"], headers=headers)
                current.pop("pending", None)
                candidate = review_actions.propose(current, body, create_service().deps)
                current["pending"] = candidate
                return JSONResponse(candidate[0], headers=headers)
            except (ValueError, csv.Error) as exc:
                return error(str(exc))
            except (OSError, sqlite3.Error):
                return error("Cannot verify local inputs or save changes. Retry.", 409)
            finally:
                if running:
                    state.finish_generation()

    def reviewed_records(batch, kind, indices, grouped=False, instructor=None, scope=None):
        """Project the rows that both files and the preview use, or refuse."""
        report = batch["report"]
        if (report["phase"] in ("running", "stopping") or
                report.get("source_job") and report["source_job"] != Path(state.last_job_dir or "").name):
            return error("Refresh the current review before downloading.", 409)
        try:
            if not inputs_match(batch):
                return error("Inputs changed. Preview the import again.", 409)
            slots = [s for s in report["slots"] if s["index"] in indices]
            if not slots or len(slots) != len(indices):
                return error("Choose current slots.", 409)
            return review_reports.project(batch["root"], slots, kind, instructor, grouped, scope)
        except (ValueError, KeyError, OSError, csv.Error, sqlite3.Error):
            return error("Could not verify the reviewed roster. Preview the inputs again.", 409)

    def reviewed_download(batch, kind, extension, indices, grouped=False, instructor=None, scope=None):
        found = reviewed_records(batch, kind, indices, grouped, instructor, scope)
        if isinstance(found, Response):
            return found
        fields, records = found
        if extension == "pdf":
            person = records[0]["instructor_name"] if instructor is not None and records else ""
            content = review_reports.pdf_bytes(kind, records, grouped, person)
            mime = "application/pdf"
        else:
            content = review_reports.csv_bytes(fields, records)
            mime = "text/csv"
        audience = "individual" if instructor is not None else "management"
        name = f"{audience}-{kind}.{extension}"
        return Response(content, media_type=mime,
                        headers={**headers, "Content-Disposition": f'attachment; filename="{name}"'})

    def report_scope(batch_id, kind, version, slots, layout, audience, instructor, finalized, selection):
        """Resolve one report request against the displayed review, or refuse it."""
        batch = workspace(batch_id)
        report = batch.get("report", {})
        if (report.get("id") != batch_id or not report.get("shared")
                or report.get("version") != version):
            return error("Review changed. Refresh the selection.", 409)
        if kind not in review_reports.TITLES:
            return error("Unknown report.", 404)
        if layout not in ("time", "instructor") or (kind != "assignment" and layout != "time"):
            return error("Choose an assignment layout.")
        iid = None
        if audience == "individual":
            if (kind != "assignment" or instructor is None or not 0 <= instructor < len(report["pool"])):
                return error("Choose one instructor for an assignment schedule.")
            iid = report["pool"][instructor]
        elif audience != "management" or instructor is not None:
            return error("Choose the report audience.")
        indices = set(range(len(report["slots"])))
        scope = None
        if selection is not None:
            confirmed_version, token, scope = batch.get("export", (None, None, None))
            if not scope or confirmed_version != version or token != selection or slots != "all":
                return error("Preview the export selection again.", 409)
            indices = set(scope)
        elif slots != "all":
            if not re.fullmatch(r"[0-9]{1,6}(?:,[0-9]{1,6})*", slots):
                return error("Choose current slots.")
            selected = {int(i) for i in slots.split(",")}
            if not selected <= indices:
                return error("Choose current slots.")
            indices = selected
        if finalized:
            indices &= {s["index"] for s in report["slots"] if s.get("finalized") and not s.get("stale")}
        return batch, indices, layout == "instructor", iid, scope

    @router.get("/{batch_id}/reports/{kind}.{extension}", **api.operation("downloadReport", None, files=("text/csv", "application/pdf"), diagnostics=True))
    def report_file(batch_id: str, kind: api.ReportKind, extension: api.Extension, version: str,
                    slots: str = "all", layout: api.Layout = "time", audience: api.Audience = "management",
                    instructor: int | None = None, finalized: bool = False, selection: str | None = None):
        with lock:
            found = report_scope(batch_id, kind, version, slots, layout, audience, instructor, finalized, selection)
            if isinstance(found, Response):
                return found
            if extension not in ("csv", "pdf"):
                return error("Unknown report.", 404)
            batch, indices, grouped, iid, scope = found
            return reviewed_download(batch, kind, extension, indices, grouped, iid, scope)

    @router.get("/{batch_id}/report-preview/{kind}", **api.operation("previewReport", reviewed.ReportPreview, diagnostics=True))
    def report_preview(batch_id: str, kind: api.ReportKind, version: str,
                       slots: str = "all", layout: api.Layout = "time", audience: api.Audience = "management",
                       instructor: int | None = None, finalized: bool = False, selection: str | None = None):
        """List exactly the rows that both file formats would contain. Changes nothing."""
        with lock:
            found = report_scope(batch_id, kind, version, slots, layout, audience, instructor, finalized, selection)
            if isinstance(found, Response):
                return found
            batch, indices, grouped, iid, scope = found
            projected = reviewed_records(batch, kind, indices, grouped, iid, scope)
            if isinstance(projected, Response):
                return projected
            fields, records = projected
            return JSONResponse(dict(
                version=version, slots=sorted(indices), fields=fields, counts=review_reports.summary(records),
                outcome=review_reports.outcome(records),
                rows=[dict(section=review_reports.heading(row, grouped), values=row) for row in records],
            ), headers=headers)

    @router.get("/{batch_id}/{item}.csv", **api.operation("downloadWeek", None, files=("text/csv",)))
    def download(batch_id: str, item: str):
        with lock:
            current = workspace(batch_id)
            report = current.get("report", {})
            if report.get("id") != batch_id:
                return error("Week unavailable.", 404)
            slots = report["slots"]
            root = current["root"]

            def export_path(row):
                version = row.get("export_version")
                if version and not re.fullmatch(r"[0-9a-f]{32}", version):
                    raise ValueError("Slot export unavailable")
                path = slot_folder(root, row) / (version + ".csv" if version else "classes_filled.csv")
                if not path.is_file() or path.resolve() != path.absolute():
                    raise ValueError("Slot export unavailable")
                return path

            scope = None
            if item.startswith("scope-"):
                version, token, scope = current.get("export", (None, None, None))
                if not scope or version != report.get("version") or item != "scope-" + token:
                    return error("Preview the export selection again.", 409)
                item = "selection"
            if report.get("shared") and item != "summary":
                indices = {s["index"] for s in slots if s["exported"]}
                kind = "assignment"
                if scope:
                    indices = set(scope)
                elif item == "finalized":
                    indices = {s["index"] for s in slots if s.get("finalized")}
                elif item.isascii() and item.isdigit() and len(item) <= 4 and int(item) in indices:
                    indices = {int(item)}
                    kind = "slot"
                elif item != "assignments":
                    return error("Slot unavailable.", 404)
                return reviewed_download(current, kind, "csv", indices, scope=scope)
            if item in ("assignments", "finalized"):
                output = io.StringIO(newline="")
                writer = csv.writer(output)
                fields = None
                try:
                    for row in slots:
                        if item == "finalized" and not row.get("finalized"):
                            continue
                        if not row["exported"]:
                            continue
                        with export_path(row).open(encoding="utf-8-sig", newline="") as source:
                            reader = csv.reader(source, strict=True)
                            header = next(reader, None)
                            if not header or (fields and header != fields):
                                raise ValueError
                            if not fields:
                                fields = header
                                writer.writerow(["date", *header])
                            for booking in reader:
                                writer.writerow([row["date"], *booking])
                except (OSError, ValueError, csv.Error):
                    return error("Could not combine slot exports. Check individual files.", 409)
                if not fields:
                    return error("No generated slots yet.", 404)
                name = f"{item}-{report['monday']}.csv"
                return Response(output.getvalue(), media_type="text/csv",
                                headers={**headers, "Content-Disposition": f'attachment; filename="{name}"'})
            if item == "summary":
                try:
                    if report.get("shared") and not inputs_match(current):
                        return error("Inputs changed. Preview the import again.", 409)
                except (OSError, ValueError, sqlite3.Error):
                    return error("Could not verify the reviewed roster. Preview the inputs again.", 409)
                output = io.StringIO(newline="")
                summary_fields = SUMMARY_FIELDS + (("weekday", "term", "through", "held", "shortage", "other_unassigned", "review_state") if report.get("shared") else ())
                summary_writer = csv.DictWriter(output, fieldnames=summary_fields, extrasaction="ignore")
                summary_writer.writeheader()
                for slot in slots:
                    # Registration labels and unsupported dates may contain arbitrary source text.
                    summary_writer.writerow({
                        key: "'" + value if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")) else value
                        for key, value in slot.items() if key in summary_fields
                    })
                name = f"week-{report['monday']}.csv"
                return Response(output.getvalue(), media_type="text/csv",
                                headers={**headers, "Content-Disposition": f'attachment; filename="{name}"'})
            if not item.isascii() or not item.isdigit() or len(item) > 4 or int(item) >= len(slots):
                return error("Slot unavailable.", 404)
            slot = slots[int(item)]
            if not slot["exported"]:
                return error("Slot has no results.", 404)
            try:
                path = export_path(slot)
            except (OSError, ValueError):
                return error("Slot export unavailable.", 404)
            return FileResponse(path, media_type="text/csv", filename=f"classes-{path.parent.name}.csv", headers=headers)

    return router
