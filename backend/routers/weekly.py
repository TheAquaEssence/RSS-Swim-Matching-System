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

from fastapi import APIRouter, BackgroundTasks, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from backend.jackrabbit_bundle import MAX_BUNDLE_BYTES
from backend.services import review_actions, review_reports, single_review
from backend.services.booking_review import staff_names
from backend.services.generation_service import GenerationService
from backend.request_validation import read_body
from backend.services.instructor_pool import prepare_instructor_pool, read_instructor_pool, available_for_slot
from backend.services.slot_review import Confirmation, Selection, describe_slots, review_selection
from backend.services.source_readiness import instructor_reference_paths, selected_path
from backend.services.weekly_matching import SUMMARY_FIELDS, generate_slot, prepare_week, slot_folder
from core.reference_snapshot import REFERENCE_KEYS


def create_weekly_router(services, create_service, rate_limit) -> APIRouter:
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
        except (OSError, ValueError, KeyError, TypeError, RecursionError, sqlite3.Error):
            return

    def response():
        return JSONResponse(current.get("report", {}), headers=headers)

    def stage(inputs, monday, choice, saved, source, ids):
        sessions = []
        if source == "database":
            try:
                text, sessions = services.repository.history_snapshot(ids)
            except (OSError, sqlite3.Error) as exc:
                raise ValueError("Cannot read the history database. Refresh sessions.") from exc
            inputs["history"] = text.encode("utf-8")
        root = jobs / f"job_{secrets.token_hex(16)}"
        root.mkdir(mode=0o700, parents=True)
        try:
            with TemporaryDirectory(dir=root) as temp:
                paths = {}
                for name, data in inputs.items():
                    paths[name] = Path(temp) / (name + ".csv")
                    paths[name].write_bytes(data)
                pool = []
                profiles = services.repository.export_instructors_solver_csv() if saved else None
                notices = []
                if monday is None:
                    pool = sorted(iid for iid, row in read_instructor_pool(paths["profiles"], notices).items()
                                  if available_for_slot(row))
                    if not pool:
                        raise ValueError("Supply at least one available instructor.")
                    resolved = Path(temp) / "resolved.csv"
                    prepare_instructor_pool(paths["profiles"], resolved, notices, profiles)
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
                                               monday, root, paths.get("history"))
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
                          history="history" in inputs, history_source=source, selected_session_ids=ids, saved=saved, warnings=warnings, phase="preview")
            if monday is None:
                report["version"] = secrets.token_hex(16)
                report["types"] = review_actions.personality_types(settings)
                report["staff"] = staff_names(resolved_rows[iid] for iid in pool)
            if source == "database":
                settings["weekly_session_ids"] = ids
            digests = review_actions.fingerprint(root, slots, profiles) if monday is None else None
            return dict(root=root, report=report, settings=settings, profiles=profiles, sessions=sessions, inputs=digests)
        except Exception:
            shutil.rmtree(root, ignore_errors=True)
            raise

    @router.post("/preview")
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
                source = str(form.get("history_source", "csv" if "history" in inputs else "none"))
                ids = []
                if source == "database":
                    ids = json.loads(str(form.get("selected_session_ids", "[]")))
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
            return response()

    @router.get("")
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

    @router.post("/{batch_id}/choices")
    async def choices(batch_id: str, request: Request):
        body = await read_body(request, Selection)
        return await run_in_threadpool(review, batch_id, body)

    def review(batch_id, body):
        with lock:
            report = current.get("report", {})
            if (report.get("id") != batch_id or not report.get("shared") or report.get("readonly")
                    or report["phase"] not in ("preview", "paused", "finished")):
                return error("Preview the current inputs again.", 409)
            if any(str(i) in body["slots"] and s.get("results") for i, s in enumerate(report["slots"])):
                return error("Use review actions to regenerate existing results.", 409)
            current.pop("pending", None)
            report.pop("revision", None)
            slots = deepcopy(report["slots"])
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

    @router.post("/{batch_id}/run")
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

    @router.post("/{batch_id}/pause")
    def pause(batch_id: str):
        with lock:
            report = current.get("report", {})
            if report.get("id") == batch_id and report["phase"] == "running":
                stop.set()
                report["phase"] = "stopping"
            return response()

    @router.post("/from-run/{job_id}")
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

    @router.post("/{batch_id}/review")
    async def propose(batch_id: str, request: Request):
        body = await read_body(request, review_actions.Action)
        return await run_in_threadpool(change, batch_id, body, False)

    @router.post("/{batch_id}/confirm")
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

    def reviewed_download(batch, kind, extension, indices, grouped=False, instructor=None, scope=None):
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
            fields, records = review_reports.project(batch["root"], slots, kind, instructor, grouped, scope)
            if extension == "pdf":
                content = review_reports.pdf_bytes(kind, records, grouped)
                mime = "application/pdf"
            else:
                content = review_reports.csv_bytes(fields, records)
                mime = "text/csv"
        except (ValueError, KeyError, OSError, csv.Error, sqlite3.Error):
            return error("Could not verify the reviewed roster. Preview the inputs again.", 409)
        audience = "individual" if instructor is not None else "management"
        name = f"{audience}-{kind}.{extension}"
        return Response(content, media_type=mime,
                        headers={**headers, "Content-Disposition": f'attachment; filename="{name}"'})

    @router.get("/{batch_id}/reports/{kind}.{extension}")
    def report_file(batch_id: str, kind: str, extension: str, version: str,
                    slots: str = "all", layout: str = "time", audience: str = "management",
                    instructor: int | None = None, finalized: bool = False, selection: str | None = None):
        with lock:
            batch = workspace(batch_id)
            report = batch.get("report", {})
            if (report.get("id") != batch_id or not report.get("shared")
                    or report.get("version") != version):
                return error("Review changed. Refresh the selection.", 409)
            if kind not in review_reports.TITLES or extension not in ("csv", "pdf"):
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
            return reviewed_download(batch, kind, extension, indices, layout == "instructor", iid, scope)

    @router.get("/{batch_id}/{item}.csv")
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
