"""Application service for one complete swimmer-matching generation job."""

from __future__ import annotations

import csv
import io
import json
import subprocess
import sys
from contextlib import nullcontext
from copy import deepcopy
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable

from backend import block_store
from backend.csv_import import (
    import_classes,
    import_instructors,
    import_students,
    is_partner_classes_csv,
    is_partner_instructors_csv,
    is_partner_students_csv,
)
from backend.spreadsheet_import import read_tabular_file_text
from backend.services.assessments import apply_saved
from backend.services.input_snapshot import finish_manifest, freeze_inputs, record_effective, review_fingerprint
from backend.services.instructor_pool import prepare_instructor_pool
from backend.services.source_readiness import (
    instructor_reference_paths, read_history, read_source_text, selected_path, selected_sources,
    synthetic_source, validate_sources,
)
from backend.services.result_files import expose_result_files
from backend.services.swimmer_review import evidence_warnings
from core.aqua_logging import diagnostic_exception_type, with_log_context
from core.roster_scope import DAYS, InputValidationError, parse_days, validate_single_slot
from solvers.python_cpsat.engine.partial_roster import instructor_trait_ids


@dataclass(frozen=True)
class GenerationDependencies:
    """Narrow boundary between generation orchestration and the host app."""

    app_root: Path
    jobs_dir: Path
    solvers_dir: Path
    logger: Any
    generate_job_id: Callable[[], str]
    resolve_from_root: Callable[[str], Path]
    input_file_problem: Callable[[Path], str | None]
    normalize_swimmers: Callable[..., int]
    build_request_json: Callable[[dict, str], str]
    run_solver: Callable[[Path, Path, Path], None]
    read_solver_result: Callable[[Path], str]
    parse_solver_result: Callable[[str], dict]
    annotate_non_response_flags: Callable[[dict, Path, Path], None]
    db_count_instructors: Callable[[], int]
    db_export_instructors_csv: Callable[[], str]
    set_last_job_dir: Callable[[str], None]
    # Capture only the sessions explicitly selected in database history mode.
    db_history_snapshot: Callable | None = None
    # Exclude concurrent writes while reading saved profiles and selected sessions.
    db_generation_read: Callable = nullcontext
    # Return the confirmed assessment in use for each Student ID.
    saved_assessments: Callable[[], dict] | None = None
    # Return the instructors staff blocked for each Student ID.
    saved_blocks: Callable[[], dict] | None = None


def first_lessons(rows):
    """Find each swimmer's first lesson in this booking. Without a class start date, use today."""
    starts: dict[str, date] = {}
    for row in rows:
        try:
            opened = date.fromisoformat(row.get("start_date", ""))
        except ValueError:
            opened = date.today()
        first = min((opened + timedelta(days=(DAYS.index(day) - opened.weekday()) % 7)
                     for day in parse_days(row.get("day_of_week"))), default=opened)
        for key in ("swimmer_1_id", "swimmer_2_id"):
            if sid := row.get(key, "").strip():
                starts[sid] = min(first, starts.get(sid, first))
    return starts


@dataclass(frozen=True)
class GenerationResult:
    payload: dict
    status_code: int = 200
    job_id: str | None = None


class GenerationService:
    """Run the matching pipeline without depending on FastAPI or server globals."""

    def __init__(self, dependencies: GenerationDependencies):
        self.deps = dependencies

    def generate(
        self,
        settings_snapshot: dict,
        *,
        selected_session_ids: list[int] | None = None,
        request_id: str | None = None,
    ) -> GenerationResult:
        job_id = self.deps.generate_job_id()
        with with_log_context(job_id=job_id, request_id=request_id):
            try:
                return self._generate(deepcopy(settings_snapshot), selected_session_ids, request_id, job_id)
            except InputValidationError as exc:
                return self._failure(str(exc), 400, job_id=job_id)
            except Exception as exc:
                self.deps.logger.error(
                    "Generation failed",
                    extra={"event": "generate_failed", "exception_type": diagnostic_exception_type(exc)},
                )
                return self._failure("Generation failed", 500, job_id=job_id)

    def _generate(
        self,
        settings_snapshot: dict,
        selected_session_ids: list[int] | None,
        request_id: str | None,
        job_id: str,
    ) -> GenerationResult:
        job_dir = self.deps.jobs_dir / job_id
        job_dir.mkdir(parents=True, exist_ok=True)
        logger = self.deps.logger
        logger.info(
            "Generate job started",
            extra={"event": "generate_started", "job_id": job_id, "request_id": request_id},
        )
        warnings: list[str] = []

        try:
            origins, manifest, saved_profiles = freeze_inputs(
                settings_snapshot, job_dir, self.deps.resolve_from_root, selected_session_ids,
                self.deps.db_history_snapshot, self.deps.db_generation_read,
                lambda: self._saved_profiles(settings_snapshot, warnings),
            )
        except FileNotFoundError as exc:
            message = "A selected input disappeared. Recheck sources." if exc.filename else str(exc)
            return self._failure(message, 400, error_kind="missing_input_file", job_id=job_id)
        except OSError:
            return self._failure("Could not copy run inputs. Check file access and storage.", 400, job_id=job_id)

        warnings.extend(manifest["history"].pop("notes", []))
        failure = self._validate_inputs(settings_snapshot, job_id, origins)
        if failure:
            return failure

        try:
            self._prepare_pool(settings_snapshot, job_dir, warnings, saved_profiles)
        except OSError:
            return self._failure("Check that the selected instructor pool is readable", 400, job_id=job_id)
        except ValueError as exc:
            return self._failure(f"Could not prepare this run's instructor pool: {exc}", 400, job_id=job_id)

        failure = self._convert_partner_files(settings_snapshot, job_dir, warnings, job_id)
        if failure:
            return failure

        # Job copies lose the demo path marker. Check the original before looking up IDs.
        if "classes" not in origins or not synthetic_source(origins["classes"]):
            self._apply_assessments(settings_snapshot, job_dir, warnings)

        booked, starts = set(), {}
        try:
            if selected_path(settings_snapshot, 'classes'):
                from solvers.python_cpsat.engine.data_loader import DataLoader
                from solvers.python_cpsat.engine.partial_roster import validate_membership

                path = self.deps.resolve_from_root(selected_path(settings_snapshot, 'classes'))
                frame = DataLoader('')._read_csv(str(path), 'classes')
                if 'class_id' in frame:
                    frame['class_id'] = frame['class_id'].str.strip()
                rows = frame.to_dict('records')
                booked = {row.get(key, "").strip() for row in rows for key in ("swimmer_1_id", "swimmer_2_id")}
                starts = first_lessons(rows)
                validate_single_slot(rows)
                from backend.services.assignment_choice import (
                    apply_choice, existing_assignments, unavailable_conflicts,
                )
                assignments = existing_assignments(rows)
                if assignments or {"swimmer_1_id", "swimmer_2_id"} & set(frame):
                    validate_membership(frame)
                record_effective(job_dir, settings_snapshot, manifest)
                fingerprint = review_fingerprint(manifest)
                manifest["assignment_fingerprint"] = fingerprint
                choice = settings_snapshot.get('assignment_choice')
                previous = settings_snapshot.get('assignment_fingerprint')
                if previous and previous != fingerprint:
                    choice = None
                mixed = (isinstance(choice, dict) and set(choice) == {a["class_id"] for a in assignments}
                         and all(v in ("keep", "reassign") for v in choice.values()))
                if assignments and not mixed and choice not in ('keep', 'reassign'):
                    return GenerationResult({'ok': False, 'error_kind': 'assignment_choice_required',
                        'error': 'Existing instructors were found. Keep these assignments or reassign them?',
                        'existing_assignments': assignments, 'assignment_fingerprint': fingerprint}, status_code=409, job_id=job_id)
                if assignments:
                    pool = DataLoader('')._read_csv(str(self.deps.resolve_from_root(
                        selected_path(settings_snapshot, 'instructors'))), 'instructors')
                    forced = unavailable_conflicts(rows, assignments, set(pool.get('instructor_id', ())))
                    if forced:
                        choice = {a["class_id"]: "reassign" if a["class_id"] in forced else
                                  choice[a["class_id"]] if isinstance(choice, dict) else choice for a in assignments}
                        warnings.extend(f"Class {cid}: {reason}" for cid, reason in forced.items())
                    apply_choice(frame, assignments, choice)
                    if choice == 'keep' or (isinstance(choice, dict) and 'keep' in choice.values()):
                        from backend.services.assignment_choice import validate_kept
                        validate_kept(frame,
                            self.deps.resolve_from_root(selected_path(settings_snapshot, 'swimmers')),
                            self.deps.resolve_from_root(selected_path(settings_snapshot, 'instructors')),
                            instructor_reference_paths(settings_snapshot, self.deps.resolve_from_root))
                # Freeze the rows seen during assignment review for this job.
                chosen_path = job_dir / 'classes_chosen.csv'
                frame.to_csv(chosen_path, index=False)
                settings_snapshot['last_selected_files']['classes'] = str(chosen_path)
        except InputValidationError as exc:
            return self._failure(f'Invalid fixed roster: {exc}', 400, job_id=job_id)
        except FileNotFoundError:
            return self._failure("A selected roster file is missing. Select it again.", 400,
                                 error_kind="missing_input_file", job_id=job_id)

        failure = self._prepare_historical_pairings(
            settings_snapshot,
            job_dir,
            warnings,
            job_id,
            booked,
            starts,
        )
        if failure:
            return failure

        failure = self._normalize_inputs(settings_snapshot, job_dir, job_id)
        if failure:
            return failure

        request_path = job_dir / "request.json"
        result_path = job_dir / "result.json"
        # The isolated loader owns roster dispatch. Only direct internal solver
        # callers may use legacy templates without explicit booking membership.
        request = json.loads(self.deps.build_request_json(settings_snapshot, job_id))
        request.setdefault("config", {})["require_fixed_roster"] = True
        request_path.write_text(json.dumps(request, indent=2), encoding="utf-8")

        finish_manifest(job_dir, settings_snapshot, manifest, request)

        solver_path = self.deps.solvers_dir / "python_cpsat" / "solver_wrapper.py"
        if not solver_path.exists():
            return self._failure("Solver is unavailable", 500, job_id=job_id)

        try:
            self.deps.run_solver(solver_path, request_path, result_path)
            result_text = self.deps.read_solver_result(result_path)
            result_payload = self.deps.parse_solver_result(result_text)
        except Exception as exc:
            message = str(exc) if isinstance(exc, RuntimeError) else "Solver execution failed"
            if message == "Solver timed out":
                return self._failure(message, 500, error_kind="solver_timeout", job_id=job_id)
            logger.error("Solver failed", extra={
                "event": "generate_solver_failed", "exception_type": diagnostic_exception_type(exc),
            })
            if message not in {
                "Solver produced no result.json", "Solver produced empty result.json",
                "Solver produced invalid result.json", "Failed to read result.json",
            }:
                message = "Solver execution failed"
            return self._failure(message, 500, error_kind="solver_failed", job_id=job_id)

        if not result_payload["ok"]:
            if result_payload.get("error_kind") == "invalid_input":
                return self._failure(result_payload["error"], 400, job_id=job_id)
            return self._failure("Solver execution failed", 500, error_kind="solver_failed", job_id=job_id)

        self._annotate_result(result_payload, settings_snapshot)
        self._ensure_profiles(request_path, job_dir)

        self.deps.set_last_job_dir(str(job_dir))
        from backend.services.result_recovery import remember_result
        try:
            remember_result(job_dir)
        except OSError:
            warnings.append('Results are available now, but last-result recovery could not be saved.')

        # Generated proposals are not evidence of completed teaching. Do not
        # automatically promote a trial run to continuity history.

        if warnings:
            existing = result_payload.get("warnings")
            result_payload["warnings"] = warnings + (
                list(existing) if isinstance(existing, list) else []
            )
            try:
                (job_dir / "generation_warnings.json").write_text(
                    json.dumps(result_payload["warnings"]),
                    encoding="utf-8",
                )
            except OSError:
                pass

        logger.info(
            "Generate job completed",
            extra={
                "event": "generate_completed",
                "job_id": job_id,
                "request_id": request_id,
                "solver_id": "python_cpsat",
            },
        )
        return GenerationResult(expose_result_files(result_payload, job_dir), job_id=job_id)

    def _saved_profiles(self, settings_snapshot, warnings):
        classes = selected_path(settings_snapshot, "classes")
        saved_profiles = None
        if settings_snapshot.get("use_db_instructors"):
            try:
                count = self.deps.db_count_instructors()
                if classes:
                    saved_profiles = self.deps.db_export_instructors_csv() if count else ""
                    if not isinstance(saved_profiles, str) or (count and not saved_profiles.strip()):
                        raise ValueError("Invalid saved profile export")
            except Exception as exc:
                self.deps.logger.warning(
                    "Instructor database unavailable",
                    extra={"event": "instructor_database_failed", "exception_type": diagnostic_exception_type(exc)},
                )
                if classes:
                    raise InputValidationError("Could not load saved profiles for the selected pool. Check the database.") from exc
                warnings.append(f"Could not read instructors from the database ({exc})")
        return saved_profiles

    def _prepare_pool(self, settings_snapshot, job_dir, warnings, saved_profiles):
        use_database = settings_snapshot.get("use_db_instructors")
        if not selected_path(settings_snapshot, "classes"):
            return
        if not use_database and not self._is_fixed_roster(settings_snapshot):
            return
        source = self.deps.resolve_from_root(selected_path(settings_snapshot, "instructors"))
        destination = job_dir / ("instructors_db.csv" if use_database else "instructors_selected.csv")
        try:
            trait_ids = instructor_trait_ids(*instructor_reference_paths(settings_snapshot, self.deps.resolve_from_root))
        except (OSError, ValueError):
            trait_ids = None  # The reference check reports the unreadable table.
        prepare_instructor_pool(source, destination, warnings, saved_profiles, trait_ids)
        settings_snapshot["last_selected_files"]["instructors"] = str(destination)

    def _apply_assessments(self, settings_snapshot, job_dir, warnings):
        """Reuse confirmed assessments and blocks by exact Student ID. Slot imports froze theirs at preview."""
        selected = selected_path(settings_snapshot, "swimmers")
        if not selected or settings_snapshot.get("assessments_applied"):
            return
        saved = self.deps.saved_assessments() if self.deps.saved_assessments else {}
        blocks = self.deps.saved_blocks() if self.deps.saved_blocks else {}
        if not saved and not blocks:
            return
        try:
            reader = csv.DictReader(io.StringIO(
                read_source_text(self.deps.resolve_from_root(selected), "swimmers"), newline=""))
            rows, headers = list(reader), list(reader.fieldnames or [])
        except (OSError, ValueError, csv.Error):
            return  # The roster checks report unreadable files.
        if "swimmer_id" not in headers or any(None in r or None in r.values() for r in rows):
            return
        before = [dict(r) for r in rows]
        if saved:
            warnings.extend(apply_saved(rows, saved))
        if blocks:
            block_store.apply_saved(rows, blocks)
            headers.append(block_store.FIELD)
        if before == rows:
            return
        path = job_dir / "swimmers_assessed.csv"
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, list(dict.fromkeys([*headers, "swimmer_type_id"])))
            writer.writeheader()
            writer.writerows(rows)
        settings_snapshot["last_selected_files"]["swimmers"] = str(path)

    def _is_fixed_roster(self, settings_snapshot: dict) -> bool:
        selected = selected_path(settings_snapshot, 'classes')
        if not selected:
            return False
        text = read_tabular_file_text(self.deps.resolve_from_root(selected))
        headers = next(csv.reader(io.StringIO(text)), [])
        return 'swimmer_1_id' in headers or 'swimmer_2_id' in headers

    def _validate_inputs(self, settings_snapshot: dict, job_id: str, origins: dict) -> GenerationResult | None:
        resolve = self.deps.resolve_from_root
        paths = selected_sources(settings_snapshot, resolve)
        for key, path in paths.items():
            if not path.is_file():
                return self._failure(
                    f"The selected {key} file no longer exists: {path.name}",
                    400, error_kind="missing_input_file", job_id=job_id,
                )

        if "classes" in paths:
            try:
                fixed = self._is_fixed_roster(settings_snapshot)
            except (OSError, ValueError, csv.Error):
                return self._failure("Check the selected classes file's format and encoding.", 400, job_id=job_id)
            if fixed or synthetic_source(origins["classes"]) or settings_snapshot.get("use_db_instructors"):
                validate_sources(origins, settings_snapshot, resolve)
            else:
                # An unlinked export must still fail the worker's required
                # membership check. Do not pass demo data even for validation.
                for key, path in origins.items():
                    if synthetic_source(path):
                        settings_snapshot["last_selected_files"][key] = ""
        else:
            fixed = False

        for key, path in paths.items():
            if key == "historical_pairings" or not selected_path(settings_snapshot, key):
                continue
            if fixed and key in {"swimmers", "instructors"}:
                # Header-only profiles/pools still yield reviewable bookings.
                continue
            if self.deps.input_file_problem(path) == "empty":
                return self._failure(
                    f"The selected {key} file has no data rows: {origins[key].name}",
                    400, error_kind="empty_input_file", job_id=job_id,
                )
        return None

    def _convert_partner_files(
        self,
        settings_snapshot: dict,
        job_dir: Path,
        warnings: list[str],
        job_id: str,
    ) -> GenerationResult | None:
        conversions = (
            ("classes", is_partner_classes_csv, import_classes, "classes_converted.csv"),
            ("swimmers", is_partner_students_csv, import_students, "swimmers_converted.csv"),
            ("instructors", is_partner_instructors_csv, import_instructors, "instructors_converted.csv"),
        )
        for key, detect, importer, output_name in conversions:
            raw_path = selected_path(settings_snapshot, key)
            if not raw_path:
                continue
            path = self.deps.resolve_from_root(raw_path)
            if not path.is_file():
                return self._failure(f"The selected {key} file is missing. Select it again.", 400,
                                     error_kind="missing_input_file", job_id=job_id)
            try:
                raw_text = read_source_text(path, key)
                if not detect(raw_text):
                    continue
                self.deps.logger.info("Detected partner format for '%s', converting…", key)
                converted, import_warnings = importer(raw_text)
                if import_warnings:
                    # Converter messages contain operator-only field values.
                    warnings.extend(import_warnings)
                    self.deps.logger.warning(
                        "Partner CSV import warnings",
                        extra={
                            "event": "partner_import_warnings",
                            "input_kind": key,
                            "warning_count": len(import_warnings),
                        },
                    )
                destination = job_dir / output_name
                destination.write_text(converted, encoding="utf-8", newline="" if key == "swimmers" else None)
                settings_snapshot["last_selected_files"][key] = str(destination)
            except Exception as exc:
                self.deps.logger.error(
                    "Partner CSV import failed",
                    extra={
                        "event": "partner_import_failed",
                        "input_kind": key,
                        "exception_type": diagnostic_exception_type(exc),
                    },
                )
                if isinstance(exc, (ValueError, csv.Error)):
                    return self._failure(f"Invalid {key} file: {exc}", 400, job_id=job_id)
                if isinstance(exc, OSError):
                    return self._failure(f"Check that the selected {key} file is readable", 400, job_id=job_id)
                return self._failure(
                    f"Unexpected error processing {key} file",
                    500,
                    job_id=job_id,
                )
        self._review_evidence(settings_snapshot, job_dir, warnings)
        return None

    def _review_evidence(self, settings_snapshot, job_dir, warnings):
        """List the evidence staff should check."""
        files = [selected_path(settings_snapshot, key) for key in ("swimmers", "classes")]
        if not all(files):
            return
        try:
            swimmers, classes = (read_source_text(self.deps.resolve_from_root(path), key)
                                 for path, key in zip(files, ("swimmers", "classes"), strict=True))
            if not settings_snapshot.get("review_issues"):
                warnings.extend(evidence_warnings(swimmers, classes))
        except (OSError, UnicodeError, csv.Error, KeyError) as exc:
            raise InputValidationError("Check the swimmer and class files' headers and rows.") from exc

    def _prepare_historical_pairings(
        self,
        settings_snapshot: dict,
        job_dir: Path,
        warnings: list[str],
        job_id: str,
        booked: set[str],
        starts: dict[str, date],
    ) -> GenerationResult | None:
        try:
            selected = selected_path(settings_snapshot, "historical_pairings")
            details: dict[str, dict] = {}
            csv_text, reviews = read_history(self.deps.resolve_from_root(selected) if selected else None,
                                             details=details, booked=booked, starts=starts)
            (job_dir / "history_evidence.json").write_text(json.dumps(details), encoding="utf-8")
            if booked and not details and not settings_snapshot.get("history_notice_shown"):
                reason = {"none": "No history chosen.", "csv": "The history CSV has nothing for these swimmers.",
                          "database": "Saved history has nothing for these swimmers."}.get(
                              settings_snapshot.get("history_source", "none"), "")
                warnings.append(f"No teaching history available. {reason} Continuity matching is unavailable.")
            path = job_dir / 'historical_pairings_current.csv'
            path.write_text(csv_text, encoding='utf-8')
            (job_dir / 'history_review.json').write_text(json.dumps(reviews), encoding='utf-8')
            warnings.extend(f'Swimmer {sid}: {reason}' for sid, reason in reviews.items())
            settings_snapshot['last_selected_files']['historical_pairings'] = str(path)
            return None
        except FileNotFoundError:
            return self._failure("The selected history file is missing. Select it again.", 400,
                                 error_kind="missing_input_file", job_id=job_id)
        except ValueError as exc:
            return self._failure(f'Could not read historical pairings for this run: {exc}', 400, job_id=job_id)

    def _normalize_inputs(
        self,
        settings_snapshot: dict,
        job_dir: Path,
        job_id: str,
    ) -> GenerationResult | None:
        swimmers = selected_path(settings_snapshot, "swimmers")
        swimmer_types = selected_path(settings_snapshot, "swimmer_types")
        if swimmers and swimmer_types:
            swimmers_path = self.deps.resolve_from_root(swimmers)
            types_path = self.deps.resolve_from_root(swimmer_types)
            if swimmers_path.exists() and types_path.exists():
                destination = job_dir / "swimmers_normalized.csv"
                try:
                    count = self.deps.normalize_swimmers(swimmers_path, types_path, destination)
                    if count:
                        settings_snapshot["last_selected_files"]["swimmers"] = str(destination)
                        self.deps.logger.info(
                            "Normalized swimmer_type_id values before solve",
                            extra={"event": "swimmer_types_normalized", "rows_changed": count},
                        )
                except (csv.Error, ValueError):
                    return self._failure(
                        "Check the swimmers CSV format and reference columns.",
                        400,
                        job_id=job_id,
                    )

        return None

    def _annotate_result(self, result_payload: dict, settings_snapshot: dict) -> None:
        swimmers = selected_path(settings_snapshot, "swimmers")
        swimmer_types = selected_path(settings_snapshot, "swimmer_types")
        if swimmers and swimmer_types:
            swimmers_path = self.deps.resolve_from_root(swimmers)
            types_path = self.deps.resolve_from_root(swimmer_types)
            if swimmers_path.exists() and types_path.exists():
                self.deps.annotate_non_response_flags(result_payload, swimmers_path, types_path)

    def _ensure_profiles(self, request_path: Path, job_dir: Path) -> None:
        if (job_dir / "profiles.json").exists():
            return
        try:
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "core.profiles.generate_profiles",
                    str(request_path),
                    str(job_dir),
                ],
                capture_output=True,
                cwd=str(self.deps.app_root),
                timeout=30,
            )
        except Exception as exc:
            self.deps.logger.debug(
                "Profile generation subprocess failed",
                extra={"event": "profile_generation_failed", "exception_type": diagnostic_exception_type(exc)},
            )

    @staticmethod
    def _failure(
        error: str,
        status_code: int,
        *,
        error_kind: str | None = None,
        job_id: str | None = None,
    ) -> GenerationResult:
        payload = {"ok": False, "error": error}
        if error_kind or status_code == 400:
            payload["error_kind"] = error_kind or "invalid_input"
        return GenerationResult(payload, status_code=status_code, job_id=job_id)
