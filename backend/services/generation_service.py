"""Application service for one complete swimmer-matching generation job."""

from __future__ import annotations

import csv
import io
import hashlib
import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from backend.csv_import import (
    import_classes,
    import_instructors,
    import_students,
    is_partner_classes_csv,
    is_partner_instructors_csv,
    is_partner_students_csv,
)
from backend.spreadsheet_import import read_tabular_file_text
from backend.services.result_files import expose_result_files
from core.aqua_logging import diagnostic_exception_type, with_log_context


@dataclass(frozen=True)
class GenerationDependencies:
    """Narrow boundary between generation orchestration and the host app."""

    app_root: Path
    jobs_dir: Path
    solvers_dir: Path
    logger: Any
    generate_job_id: Callable[[], str]
    resolve_from_root: Callable[[str], Path]
    sanitize_instructor_profile: Callable[[dict | None], dict]
    input_file_problem: Callable[[Path], str | None]
    read_csv_id_set: Callable[[Path, str], set[str] | None]
    filter_historical_pairings: Callable[..., tuple[str, int, int]]
    should_default_to_empty_historical: Callable[[dict], bool]
    write_empty_historical_pairings: Callable[[Path], None]
    normalize_swimmers: Callable[..., int]
    normalize_instructors: Callable[..., tuple[int, list[str]]]
    build_request_json: Callable[[dict, str], str]
    run_solver: Callable[[Path, Path, Path], None]
    read_solver_result: Callable[[Path], str]
    parse_solver_result: Callable[[str], dict]
    annotate_non_response_flags: Callable[[dict, Path, Path], None]
    annotate_default_instructor_flags: Callable[[dict, Path], None]
    db_count_instructors: Callable[[], int]
    db_export_instructors_csv: Callable[[], str]
    db_load_historical_csv: Callable[..., str]
    db_save_session: Callable[..., int]
    set_last_job_dir: Callable[[str], None]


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
            return self._generate(settings_snapshot, selected_session_ids, request_id, job_id)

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
        default_profile = self.deps.sanitize_instructor_profile(
            settings_snapshot.get("default_instructor_profile")
        )
        warnings: list[str] = []

        try:
            self._use_database_instructors(settings_snapshot, job_dir, warnings)
        except (OSError, ValueError) as exc:
            return self._failure(f"Could not prepare this run's instructor pool: {exc}", 400, job_id=job_id)

        failure = self._validate_inputs(settings_snapshot, job_id)
        if failure:
            return failure

        failure = self._convert_partner_files(
            settings_snapshot,
            job_dir,
            default_profile,
            warnings,
            job_id,
        )
        if failure:
            return failure

        try:
            if self._selected_path(settings_snapshot, 'classes'):
                from core.roster_scope import validate_single_slot
                from solvers.python_cpsat.engine.data_loader import DataLoader

                path = self.deps.resolve_from_root(self._selected_path(settings_snapshot, 'classes'))
                frame = DataLoader('')._read_csv(str(path), 'classes')
                rows = frame.to_dict('records')
                validate_single_slot(rows)
                from backend.services.assignment_choice import existing_assignments, apply_choice
                assignments = existing_assignments(rows)
                fingerprint = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
                choice = settings_snapshot.get('assignment_choice')
                previous = settings_snapshot.get('assignment_fingerprint')
                if previous and previous != fingerprint:
                    choice = None
                if assignments and choice not in ('keep', 'reassign'):
                    return GenerationResult({'ok': False, 'error_kind': 'assignment_choice_required',
                        'error': 'Existing instructors were found. Keep these assignments or reassign them?',
                        'existing_assignments': assignments, 'assignment_fingerprint': fingerprint}, status_code=409, job_id=job_id)
                if assignments:
                    apply_choice(frame, assignments, choice)
                    if choice == 'keep':
                        from backend.services.assignment_choice import validate_kept
                        validate_kept(frame,
                            self.deps.resolve_from_root(self._selected_path(settings_snapshot, 'swimmers')),
                            self.deps.resolve_from_root(self._selected_path(settings_snapshot, 'instructors')))
                    chosen_path = job_dir / 'classes_chosen.csv'
                    frame.to_csv(chosen_path, index=False)
                    settings_snapshot['last_selected_files']['classes'] = str(chosen_path)
        except (OSError, ValueError) as exc:
            return self._failure(f'Invalid fixed roster: {exc}', 400, job_id=job_id)

        failure = self._prepare_historical_pairings(
            settings_snapshot,
            job_dir,
            selected_session_ids,
            warnings,
            job_id,
        )
        if failure:
            return failure

        failure = self._normalize_inputs(
            settings_snapshot,
            job_dir,
            default_profile,
            job_id,
        )
        if failure:
            return failure

        request_path = job_dir / "request.json"
        result_path = job_dir / "result.json"
        request_path.write_text(
            self.deps.build_request_json(settings_snapshot, job_id),
            encoding="utf-8",
        )

        solver_path = self.deps.solvers_dir / "python_cpsat" / "solver_wrapper.py"
        if not solver_path.exists():
            return self._failure("Solver is unavailable", 500, job_id=job_id)

        try:
            self.deps.run_solver(solver_path, request_path, result_path)
        except RuntimeError as exc:
            kind = "solver_timeout" if str(exc) == "Solver timed out" else "solver_failed"
            return self._failure(str(exc), 500, error_kind=kind, job_id=job_id)

        try:
            result_text = self.deps.read_solver_result(result_path)
            result_payload = self.deps.parse_solver_result(result_text)
        except RuntimeError as exc:
            return self._failure(str(exc), 500, error_kind="solver_failed", job_id=job_id)

        self._annotate_result(result_payload, settings_snapshot)
        self._ensure_profiles(request_path, job_dir)

        if not result_payload["ok"]:
            return self._failure(
                "Solver execution failed",
                500,
                error_kind="solver_failed",
                job_id=job_id,
            )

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

    def _use_database_instructors(
        self,
        settings_snapshot: dict,
        job_dir: Path,
        warnings: list[str],
    ) -> None:
        if not settings_snapshot.get("use_db_instructors"):
            return
        fixed_roster = self._is_fixed_roster(settings_snapshot)
        pool = None
        if fixed_roster:
            selected = self._selected_path(settings_snapshot, "instructors")
            if not selected:
                raise ValueError("Select an instructor pool for this run")
            pool_text = read_tabular_file_text(self.deps.resolve_from_root(selected))
            pool_reader = csv.DictReader(io.StringIO(pool_text))
            if 'instructor_id' not in (pool_reader.fieldnames or []):
                raise ValueError("The selected pool must contain instructor_id")
            pool_rows = list(pool_reader)
            pool = {r['instructor_id'].strip(): r for r in pool_rows}
            if len(pool) != len(pool_rows):
                raise ValueError("The selected instructor pool contains duplicate IDs")
            if '' in pool:
                raise ValueError("The selected instructor pool has a missing ID")
        try:
            count = self.deps.db_count_instructors()
            if count > 0:
                path = job_dir / "instructors_db.csv"
                exported = self.deps.db_export_instructors_csv()
                if pool is not None:
                    reader = csv.DictReader(io.StringIO(exported))
                    profiles = {r['instructor_id']: r for r in reader}
                    output = io.StringIO()
                    writer = csv.DictWriter(output, fieldnames=reader.fieldnames, extrasaction='ignore')
                    writer.writeheader()
                    writer.writerows(profiles.get(iid, row) for iid, row in pool.items())
                    exported = output.getvalue()
                path.write_text(exported, encoding="utf-8")
                settings_snapshot["last_selected_files"]["instructors"] = str(path)
                self.deps.logger.info(
                    "Using instructors from DB",
                    extra={"event": "instructors_from_db", "rows": count},
                )
            else:
                self.deps.logger.warning(
                    "Instructor database empty, falling back to file",
                    extra={"event": "instructor_database_empty"},
                )
                warnings.append(
                    "Database instructors enabled but the database is empty — "
                    "falling back to the selected instructors file."
                )
        except Exception as exc:
            if fixed_roster:
                raise ValueError("Could not load saved profiles for the selected pool") from exc
            self.deps.logger.warning(
                "DB instructors failed, falling back to file",
                extra={"event": "instructor_database_failed", "exception_type": diagnostic_exception_type(exc)},
            )
            warnings.append(
                f"Could not read instructors from the database ({exc}) — "
                "falling back to the selected instructors file."
            )

    def _is_fixed_roster(self, settings_snapshot: dict) -> bool:
        selected = self._selected_path(settings_snapshot, 'classes')
        if not selected:
            return False
        text = read_tabular_file_text(self.deps.resolve_from_root(selected))
        headers = next(csv.reader(io.StringIO(text)), [])
        return 'swimmer_1_id' in headers or 'swimmer_2_id' in headers

    def _validate_inputs(self, settings_snapshot: dict, job_id: str) -> GenerationResult | None:
        for key in ("classes", "swimmers", "instructors"):
            raw_path = self._selected_path(settings_snapshot, key)
            if not raw_path:
                continue
            path = self.deps.resolve_from_root(raw_path)
            problem = self.deps.input_file_problem(path)
            if problem == "missing":
                return self._failure(
                    f"The selected {key} file no longer exists: {path.name}",
                    400,
                    error_kind="missing_input_file",
                    job_id=job_id,
                )
            if problem == "empty":
                if key in {'swimmers', 'instructors'} and self._is_fixed_roster(settings_snapshot):
                    continue
                return self._failure(
                    f"The selected {key} file has no data rows: {path.name}",
                    400,
                    error_kind="empty_input_file",
                    job_id=job_id,
                )
        return None

    def _convert_partner_files(
        self,
        settings_snapshot: dict,
        job_dir: Path,
        default_profile: dict,
        warnings: list[str],
        job_id: str,
    ) -> GenerationResult | None:
        from backend.student_conversion import request_warnings

        review_inputs = {}
        students_converted = False
        conversions = (
            ("classes", is_partner_classes_csv, import_classes, "classes_converted.csv"),
            ("swimmers", is_partner_students_csv, import_students, "swimmers_converted.csv"),
            ("instructors", is_partner_instructors_csv, import_instructors, "instructors_converted.csv"),
        )
        for key, detect, importer, output_name in conversions:
            raw_path = self._selected_path(settings_snapshot, key)
            if not raw_path:
                continue
            path = self.deps.resolve_from_root(raw_path)
            if not path.exists():
                continue
            try:
                if key == "swimmers" and path.suffix.lower() == ".csv":
                    # Preserve quoted line breaks in descriptions and requests.
                    raw_text = path.read_text(encoding="utf-8-sig", newline="")
                else:
                    raw_text = read_tabular_file_text(path)
                if not detect(raw_text):
                    if key in {"swimmers", "instructors"}:
                        review_inputs[key] = raw_text
                    continue
                self.deps.logger.info("Detected partner format for '%s', converting…", key)
                if key == "instructors":
                    converted, import_warnings = import_instructors(
                        raw_text,
                        default_profile=default_profile,
                    )
                else:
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
                if key in {"swimmers", "instructors"}:
                    review_inputs[key] = converted
                if key == "swimmers":
                    students_converted = True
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
                    return self._failure(f"Could not read {key} file: {exc}", 400, job_id=job_id)
                return self._failure(
                    f"Unexpected error processing {key} file: {exc}",
                    500,
                    job_id=job_id,
                )
        if "swimmers" in review_inputs:
            try:
                warnings.extend(request_warnings(
                    review_inputs["swimmers"], review_inputs.get("instructors", ""),
                    already_reviewed=students_converted,
                ))
            except csv.Error:
                return self._failure("Invalid CSV while reviewing instructor requests", 400, job_id=job_id)
        return None

    def _prepare_historical_pairings(
        self,
        settings_snapshot: dict,
        job_dir: Path,
        selected_session_ids: list[int] | None,
        warnings: list[str],
        job_id: str,
    ) -> GenerationResult | None:
        from backend.history_reduction import reduce_database_history
        try:
            selected = self._selected_path(settings_snapshot, 'historical_pairings')
            csv_text = (read_tabular_file_text(self.deps.resolve_from_root(selected)) if selected
                        else 'swimmer_id,instructor_id,session,num_sessions\n')
            csv_text, reviews = reduce_database_history(csv_text)
            path = job_dir / 'historical_pairings_current.csv'
            path.write_text(csv_text, encoding='utf-8')
            (job_dir / 'history_review.json').write_text(json.dumps(reviews), encoding='utf-8')
            warnings.extend(f'Swimmer {sid}: {reason}' for sid, reason in reviews.items())
            settings_snapshot['last_selected_files']['historical_pairings'] = str(path)
            return None
        except (OSError, ValueError) as exc:
            return self._failure(f'Could not read historical pairings for this run: {exc}', 400, job_id=job_id)

    def _normalize_inputs(
        self,
        settings_snapshot: dict,
        job_dir: Path,
        default_profile: dict,
        job_id: str,
    ) -> GenerationResult | None:
        swimmers = self._selected_path(settings_snapshot, "swimmers")
        swimmer_types = self._selected_path(settings_snapshot, "swimmer_types")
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
                except Exception as exc:
                    return self._failure(
                        f"Could not normalize swimmers file: {exc}",
                        400,
                        job_id=job_id,
                    )

        instructors = self._selected_path(settings_snapshot, "instructors")
        if self._is_fixed_roster(settings_snapshot):
            # The worker partitions incomplete profiles without inventing defaults.
            return None
        colors = self._selected_path(settings_snapshot, "personality_colors")
        styles = self._selected_path(settings_snapshot, "instructor_styles")
        if instructors and colors and styles:
            instructors_path = self.deps.resolve_from_root(instructors)
            colors_path = self.deps.resolve_from_root(colors)
            styles_path = self.deps.resolve_from_root(styles)
            if instructors_path.exists() and colors_path.exists() and styles_path.exists():
                destination = job_dir / "instructors_normalized.csv"
                try:
                    count, _ = self.deps.normalize_instructors(
                        instructors_path,
                        colors_path,
                        styles_path,
                        destination,
                        default_profile,
                    )
                    if count:
                        settings_snapshot["last_selected_files"]["instructors"] = str(destination)
                        self.deps.logger.info(
                            "Normalized instructor profile defaults before solve",
                            extra={"event": "instructor_profiles_normalized", "rows_changed": count},
                        )
                except Exception as exc:
                    return self._failure(
                        f"Could not normalize instructors file: {exc}",
                        400,
                        job_id=job_id,
                    )
        return None

    def _annotate_result(self, result_payload: dict, settings_snapshot: dict) -> None:
        swimmers = self._selected_path(settings_snapshot, "swimmers")
        swimmer_types = self._selected_path(settings_snapshot, "swimmer_types")
        if swimmers and swimmer_types:
            swimmers_path = self.deps.resolve_from_root(swimmers)
            types_path = self.deps.resolve_from_root(swimmer_types)
            if swimmers_path.exists() and types_path.exists():
                self.deps.annotate_non_response_flags(result_payload, swimmers_path, types_path)

        instructors = self._selected_path(settings_snapshot, "instructors")
        if instructors:
            instructors_path = self.deps.resolve_from_root(instructors)
            if instructors_path.exists():
                self.deps.annotate_default_instructor_flags(result_payload, instructors_path)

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
        except Exception:
            pass

    @staticmethod
    def _selected_path(settings_snapshot: dict, key: str) -> str:
        if key == 'historical_pairings':
            return settings_snapshot['last_selected_files'].get(key, '')
        return (
            settings_snapshot["last_selected_files"].get(key)
            or settings_snapshot["default_files"].get(key, "")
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
        if error_kind:
            payload["error_kind"] = error_kind
        return GenerationResult(payload, status_code=status_code, job_id=job_id)
