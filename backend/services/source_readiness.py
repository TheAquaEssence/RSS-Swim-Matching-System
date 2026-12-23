"""Check the selected slot without publishing a job or changing any sources."""

import csv
import io
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.csv_import import import_classes, import_students, is_partner_classes_csv, is_partner_students_csv
from backend.history_reduction import reduce_database_history
from backend.services.assignment_choice import existing_assignments
from backend.services.instructor_pool import prepare_instructor_pool
from backend.services.swimmer_review import resolve_source_levels
from backend.spreadsheet_import import read_tabular_file_text
from core.roster_scope import InputValidationError, validate_csv_shape, validate_single_slot
from solvers.python_cpsat.engine.data_loader import DataLoader
from solvers.python_cpsat.engine.partial_roster import (
    instructor_trait_ids, prepare_partial_roster, validate_membership,
)


RUN_SOURCES = ("classes", "swimmers", "instructors", "historical_pairings")


def selected_path(settings, key):
    """Only reference tables have an implicit fallback after a selection is cleared."""
    selected = settings["last_selected_files"].get(key, "")
    return selected if key in RUN_SOURCES else selected or settings["default_files"].get(key, "")


def synthetic_source(path: Path) -> bool:
    """Recognize bundled, provisioned, generated and edited demo inputs."""
    markers = {("examples", "demo"), ("data", "app_samples"), ("data", "generated"), ("run_edits", "demo")}
    return any(parent.parts[-2:] in markers for parent in path.resolve().parents)


def selected_sources(settings, resolve):
    return {key: resolve(value) for key in RUN_SOURCES if (value := selected_path(settings, key))}


def validate_sources(paths, settings, resolve):
    """Run this again at generation time, before replacing selections with job paths."""
    demo = synthetic_source(paths["classes"])
    if "instructors" not in paths:
        raise InputValidationError("Select an available instructor pool for this slot.")
    default = settings["default_files"].get("instructors")
    default_pool = default and paths["instructors"].resolve() == resolve(default).resolve()
    if (
        synthetic_source(paths["instructors"]) != demo
        or (demo and settings.get("use_db_instructors"))
        or (not demo and default_pool)
    ):
        raise InputValidationError(
            "Use the demo instructor CSV with a demo roster. For other rosters, select the "
            "available instructor pool for this slot."
        )
    if "swimmers" not in paths:
        raise InputValidationError("Select swimmer profiles for this slot.")
    if synthetic_source(paths["swimmers"]) != demo:
        raise InputValidationError("Cannot mix demo and independent files. Select swimmers for this roster.")
    if "historical_pairings" in paths and synthetic_source(paths["historical_pairings"]) != demo:
        raise InputValidationError("Cannot mix demo and independent files. Select matching history or use no history.")


def read_source_text(path, key):
    if key == "swimmers" and path.suffix.lower() == ".csv":
        # Keep line breaks in descriptions during conversion.
        text = path.read_text(encoding="utf-8-sig", newline="")
    else:
        text = read_tabular_file_text(path)
    validate_csv_shape(io.StringIO(text, newline=""), key)
    return text


def read_history(path, *, details=None, booked=None):
    try:
        text = read_source_text(path, "historical pairings") if path else "swimmer_id,instructor_id,session,num_sessions\n"
    except UnicodeError as exc:
        raise InputValidationError("Check the history file's UTF-8 encoding.") from exc
    try:
        return reduce_database_history(text, details=details, booked=booked)
    except ValueError as exc:
        # Only the reducer's validation messages describe operator corrections.
        raise InputValidationError(str(exc)) from exc


@contextmanager
def readiness_directory(app_data_root: Path):
    root = app_data_root.resolve()
    imports = (root / "data" / "imports").resolve()
    if not imports.is_relative_to(root):
        raise InputValidationError("Check the application data directory before previewing files.")
    imports.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=imports, prefix="readiness-") as scratch:
        yield Path(scratch)


def preview_swimmers(path, directory):
    return _preview_csv(path, "swimmers", directory, is_partner_students_csv, import_students)


def _preview_csv(path, key, directory, detect, convert):
    try:
        text = read_source_text(path, key)
        if not detect(text):
            if path.suffix.lower() != ".csv":
                raise InputValidationError(f"Select an internal {key} CSV or a supported Jackrabbit export.")
            return path
        converted, _ = convert(text)
    except InputValidationError:
        raise
    except (ValueError, csv.Error) as exc:
        raise InputValidationError(f"Check the {key} file's headers, encoding and rows.") from exc
    destination = directory / f"{key}.csv"
    destination.write_text(converted, encoding="utf-8", newline="")
    return destination


def _preview_pool(path, using_db, repository, directory, trait_ids):
    profiles = None
    if using_db:
        try:
            # Opening an absent SQLite file can create it, even for a read.
            if not repository.db_path.is_file():
                raise FileNotFoundError
            profiles = repository.export_instructors_solver_csv()
        except Exception as exc:
            raise InputValidationError("Cannot load saved profiles. Check the instructor database.") from exc
    destination = directory / "pool.csv"
    try:
        review = prepare_instructor_pool(path, destination, [], profiles, trait_ids)
    except ValueError as exc:
        raise InputValidationError(
            "Check the available instructor pool for missing or duplicate IDs and invalid rows."
        ) from exc
    return destination, review


def instructor_reference_paths(settings, resolve):
    return resolve(selected_path(settings, "personality_colors")), resolve(selected_path(settings, "instructor_styles"))


def _check_slot(paths, settings, resolve, repository, directory):
    reader = DataLoader("")
    classes = _preview_csv(paths["classes"], "classes", directory, is_partner_classes_csv, import_classes)
    frame = reader._read_csv(classes, "classes")
    # Give a class-only export a useful correction even before other files are selected.
    validate_single_slot(frame.to_dict("records"))
    validate_membership(frame)
    bookings = frame.to_dict("records")
    assignments = existing_assignments(bookings)
    validate_sources(paths, settings, resolve)
    using_db = settings.get("use_db_instructors", False)
    swimmers = preview_swimmers(paths["swimmers"], directory)
    if resolved := resolve_source_levels(
        read_source_text(Path(swimmers), "swimmers"), read_source_text(Path(classes), "classes")
    ):
        swimmers = directory / "swimmers_reviewed.csv"
        swimmers.write_text(resolved, encoding="utf-8", newline="")
    references = instructor_reference_paths(settings, resolve)
    pool, review = _preview_pool(paths["instructors"], using_db, repository, directory, instructor_trait_ids(*references))
    partial = prepare_partial_roster(
        classes, swimmers, pool, None, directory,
        reference_paths=references, require_fixed_roster=True, preview=True,
    )
    usable = len(reader._read_csv(partial.paths["instructors"], "instructors"))
    incomplete = len(partial.incomplete_instructors)
    disputed = sum(bool(item["conflicts"]) for item in review)
    groups = list(partial.groups.values())
    unregistered = [
        sid for sid, detail in partial.diagnostics.items() if "class_id" not in detail
    ]
    needs_review = bool(groups or unregistered or incomplete or disputed or usable < len(bookings))
    return {
        "status": "partial" if needs_review else "ready",
        "can_generate": True,
        "group_count": len(bookings),
        "incomplete_groups": groups,
        "unregistered_swimmer_ids": unregistered,
        "existing_assignment_count": len(assignments),
        "pool": {"mode": "database" if using_db else "csv", "usable": usable, "incomplete": incomplete,
                 "disputed": disputed},
    }


def source_readiness(settings, resolve, repository, app_data_root: Path):
    """Return IDs and actionable corrections only. Never expose raw conversion warnings."""
    report = {"status": "blocked", "can_generate": False, "error_kind": "invalid_input"}
    try:
        paths = selected_sources(settings, resolve)
        report["sources"] = {
            key: {"selected": key in paths, "synthetic": key in paths and synthetic_source(paths[key])}
            for key in RUN_SOURCES
        }
        for key, path in paths.items():
            if not path.is_file():
                message = ("The selected history file is missing. Select it again or use no history."
                           if key == "historical_pairings" else f"The selected {key} file is missing. Select it again.")
                return dict(report, error_kind="missing_input_file", error=message)
        if "classes" not in paths:
            raise InputValidationError("Select a fixed class roster for this slot.")
        # The shared converters and partial roster writer need paths. Keep
        # their scratch files private and discard them on every exit.
        with readiness_directory(app_data_root) as scratch:
            summary = _check_slot(paths, settings, resolve, repository, scratch)
        read_history(paths.get("historical_pairings"))
        return {"sources": report["sources"], **summary}
    except InputValidationError as exc:
        report["error"] = str(exc)
    except Exception:
        report.update(error_kind="source_check_failed", error="Could not check the selected files. Recheck sources.")
    return report
