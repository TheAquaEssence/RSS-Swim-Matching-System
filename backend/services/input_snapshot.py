"""Capture run inputs once in the private job, before interpreting their contents."""

import hashlib
import json
import shutil
from pathlib import Path

from backend.history_reduction import history_csv
from backend.past_classes import SAVED_NAME, merge_past_classes
from backend.services.run_history import apply_edits
from backend.services.source_readiness import (
    read_source_text,
    selected_path,
    selected_sources,
    synthetic_source,
)
from core.reference_snapshot import REFERENCE_KEYS
from core.roster_scope import InputValidationError


def _signature(path):
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def _digest(content):
    return hashlib.sha256(content).hexdigest()


def _record(job, path, source):
    with path.open("rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
    return {
        "snapshot": path.relative_to(job).as_posix(),
        "source": source,
        "sha256": digest,
    }


def _copy(path, destination):
    with path.open("rb") as source, destination.open("xb") as target:
        shutil.copyfileobj(source, target)


def freeze_inputs(
    settings, job, resolve, ids, get_sessions, database_read, get_profiles
):
    """Redirect only the private settings copy. Never re-open an original after capture."""
    folder = job / "inputs"
    selected = settings["last_selected_files"]
    csv_path = selected.get("historical_pairings")
    mode = settings.get("history_source")
    if mode is None:
        classes = selected_sources(settings, resolve).get("classes")
        demo = classes is not None and synthetic_source(classes)
        mode = "csv" if csv_path else "none" if demo or get_sessions is None else "database"
    settings["history_source"] = mode
    if mode not in ("csv", "database", "none"):
        raise InputValidationError("Choose CSV, database sessions or no history.")
    if mode == "csv" and not csv_path:
        raise InputValidationError("Select a history CSV or choose no history.")
    if mode != "csv":
        selected["historical_pairings"] = ""
    paths = selected_sources(settings, resolve)
    if (
        "classes" in paths
        and "instructors" in paths
        and synthetic_source(paths["instructors"])
        and not synthetic_source(paths["classes"])
        and settings.get("use_db_instructors")
    ):
        raise InputValidationError(
            "Select the available instructor pool for this slot instead of the demo pool."
        )
    folder.mkdir()
    if mode == "database" and "classes" in paths and synthetic_source(paths["classes"]):
        raise InputValidationError(
            "Use the matching demo CSV or no history for a demo roster."
        )
    history = {
        "source": mode,
        "session_ids": ids or [] if mode == "database" else [],
        "sessions": [],
    }
    manifest = {
        "history": history,
        "files": {},
        "use_db_instructors": bool(settings.get("use_db_instructors")),
    }
    sources = dict(paths)
    for key in REFERENCE_KEYS:
        if value := selected_path(settings, key):
            sources[key] = resolve(value)
    if mode != "none" and "classes" in paths and (past := paths["classes"].with_name(SAVED_NAME)).is_file():
        sources["past_classes"] = past
    before = {}
    for key, path in sources.items():
        if not path.is_file():
            raise FileNotFoundError(
                f"The selected {key} file no longer exists: {path.name}"
            )
        before[key] = _signature(path)
    for key, path in sources.items():
        destination = folder / (key + path.suffix.lower())
        _copy(path, destination)
        manifest["files"][key] = _record(job, destination, str(path))
        selected[key] = str(destination)
    with database_read():
        saved_profiles = get_profiles()
        if mode == "database":
            try:
                text, history["sessions"] = get_sessions(ids)
            except ValueError as exc:
                raise InputValidationError(str(exc)) from exc
            except Exception as exc:
                raise InputValidationError(
                    "Cannot read the history database. Check storage and refresh sessions."
                ) from exc
    if mode == "database":
        history["session_ids"] = [session["id"] for session in history["sessions"]] if ids is None else ids
        destination = folder / "stored_history.csv"
        destination.write_text(text, encoding="utf-8", newline="")
        selected["historical_pairings"] = str(destination)
        manifest["files"]["historical_pairings"] = _record(job, destination, "database")
    if past := selected.pop("past_classes", None):
        original = selected.get("historical_pairings")
        text = read_source_text(Path(original), "historical pairings") if original else history_csv([])
        try:
            text, history["notes"] = merge_past_classes(text, Path(past).read_text(encoding="utf-8"))
        except ValueError as exc:
            raise InputValidationError(str(exc)) from exc
        destination = folder / "estimated_history.csv"
        destination.write_text(text, encoding="utf-8", newline="")
        if original:
            manifest["files"]["supplied_history"] = manifest["files"]["historical_pairings"]
        selected["historical_pairings"] = str(destination)
        manifest["files"]["historical_pairings"] = _record(job, destination, "past classes")
    if edits := settings.get("history_edits"):
        original = selected.get("historical_pairings")
        text = read_source_text(Path(original), "historical pairings") if original else history_csv([])
        destination = folder / "edited_history.csv"
        destination.write_text(apply_edits(text, edits), encoding="utf-8", newline="")
        if original:
            manifest["files"]["unedited_history"] = manifest["files"]["historical_pairings"]
        selected["historical_pairings"] = str(destination)
        manifest["files"]["historical_pairings"] = _record(job, destination, "staff corrections")
        history["edits"] = edits
    if any(_signature(path) != before[key] for key, path in sources.items()):
        raise InputValidationError(
            "An input changed while copying. Recheck sources and try again."
        )
    return paths, manifest, saved_profiles


def record_effective(job, settings, manifest):
    for key, path in selected_sources(settings, Path).items():
        if path.is_relative_to(job):
            manifest["files"]["effective_" + key] = _record(job, path, key)


def review_fingerprint(manifest):
    # Job directory names vary across the initial review and the confirmation.
    return _digest(json.dumps(manifest, sort_keys=True).encode())


def finish_manifest(job, settings, manifest, request):
    record_effective(job, settings, manifest)
    manifest["config"] = request["config"]
    manifest["assignment_choice"] = settings.get("assignment_choice")
    manifest["request_sha256"] = _digest((job / "request.json").read_bytes())
    (job / "inputs" / "manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
