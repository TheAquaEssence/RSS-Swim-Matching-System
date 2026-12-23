"""Locate the active code and run the focused checks for one task."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
ENGINE = "solvers/python_cpsat/engine"
FIXED = f"{ENGINE}/fixed_class_workflow.py"


class Task(NamedTuple):
    sources: tuple[str, ...]
    tests: tuple[str, ...]


# A source can include a unique fragment after ":" to locate a definition or call.
TASKS = {
    "import": Task(
        ("docs/jackrabbit-exporter.md", "backend/jackrabbit_roster.py"),
        ("backend/tests/test_jackrabbit_roster.py",),
    ),
    "keep": Task(
        (
            "renderer/src/slots/Existing.tsx",
            "backend/services/generation_service.py:validate_kept(",
            "backend/services/assignment_choice.py:def validate_kept(",
            f"{FIXED}:def preassigned_pass_fixed_rosters(",
        ),
        (
            "backend/tests/test_run_lifecycle.py::test_keep_cannot_override_second_member_qualification",
            "backend/tests/test_synthetic_acceptance.py::test_keep_and_reassign_check_second_member",
        ),
    ),
    "history": Task(
        (
            "backend/history_reduction.py:def reduce_database_history(",
            "solvers/python_cpsat/solver_wrapper.py:= continuity_pass_fixed_rosters(",
            f"{FIXED}:def continuity_pass_fixed_rosters(",
        ),
        (
            "backend/tests/test_matching_trust.py::test_history_conflicts_are_skipped_and_supplied_counts_preserved",
            "backend/tests/test_matching_trust.py::test_reduced_history_keeps_longer_relationship_first_in_continuity",
        ),
    ),
    "rankings": Task(
        (
            "renderer/src/maintenance/Rankings.tsx",
            "backend/routers/rankings.py:class RankingsSave(",
            "backend/services/rankings_editor.py:def build_ranking_rows(",
        ),
        ("backend/tests/test_rankings_editor.py",),
    ),
    "partial": Task(
        (
            f"{ENGINE}/partial_roster.py:def prepare_partial_roster(",
            f"{ENGINE}/unassigned_reasons.py:def diagnose_fixed_booking(",
        ),
        (
            "backend/tests/test_partial_run.py",
            "backend/tests/test_synthetic_acceptance.py",
        ),
    ),
    "solver": Task(
        (
            f"{FIXED}:def _build_fixed_class_model(",
            f"{ENGINE}/flow_priorities.py",
            f"{ENGINE}/slot_flow.py",
            f"{ENGINE}/slot_quality.py",
            f"{ENGINE}/hard_constraints.py",
            f"{ENGINE}/config.py",
            f"{FIXED}:def validate_fixed_matches(",
        ),
        (
            f"{ENGINE}/tests/test_slot_continuity.py",
            f"{ENGINE}/tests/test_slot_objectives.py",
            f"{ENGINE}/tests/test_slot_flow.py",
            f"{ENGINE}/tests/test_hard_constraints.py",
            f"{ENGINE}/tests/test_age_boundaries.py",
            "backend/tests/test_slot_optimizer_cutover.py",
            "backend/tests/test_synthetic_acceptance.py",
        ),
    ),
    "scores": Task(
        (
            "core/scoring/compatibility_scorer.py",
            f"{ENGINE}/booking_scores.py",
            "core/reference_snapshot.py",
            "backend/xai_router.py",
            "backend/explanations/what_if.py",
        ),
        (
            "core/scoring/tests/",
            "backend/tests/test_slot_quality.py",
            "backend/tests/test_matching_trust.py",
            "backend/tests/test_explanation_data_manager.py",
            "backend/tests/test_explanation_what_if.py",
        ),
    ),
    "profiles": Task(
        ("renderer/src/maintenance/Swimmers.tsx", "backend/routers/swimmers.py", "core/profiles/"),
        ("backend/tests/test_swimmer_editor.py",),
    ),
    "api": Task(
        ("backend/server.py", "backend/routers/", "backend/request_validation.py"),
        (
            "backend/tests/test_application_factory.py",
            "backend/tests/test_mutating_routes.py",
        ),
    ),
    "storage": Task(
        (
            "docs/persistence-safety.md",
            "backend/services/storage.py",
            "backend/services/result_recovery.py",
        ),
        (
            "backend/tests/test_storage_service.py",
            "backend/tests/test_result_recovery.py",
        ),
    ),
    "review": Task(
        (
            "renderer/index.html",
            "renderer/src/MatchingApp.tsx",
            "renderer/src/review/",
            "renderer/src/tokens.css",
        ),
        (
            "backend/tests/test_synthetic_acceptance.py",
            "backend/tests/test_run_lifecycle.py",
        ),
    ),
    "handoff": Task(
        ("backend/server.py", "renderer/index.html"),
        (
            "backend/tests/test_application_factory.py",
            "backend/tests/test_jackrabbit_roster.py",
            "backend/tests/test_partial_run.py",
            "backend/tests/test_run_lifecycle.py",
            "backend/tests/test_swimmer_editor.py",
            "backend/tests/test_matching_trust.py",
        ),
    ),
    "pipeline": Task(
        (
            "data_generation/acceptance_fixtures.py",
            "backend/solver_worker.py",
            "data_generation/reconcile_fixed_roster.py",
        ),
        ("backend/tests/test_synthetic_acceptance.py",),
    ),
}


def locate(source: str) -> str:
    path, _, fragment = source.partition(":")
    file = ROOT / path
    if not file.exists():
        raise FileNotFoundError(path)
    if not fragment:
        return path
    lines = file.read_text(encoding="utf-8").splitlines()
    hits = [n for n, line in enumerate(lines, 1) if fragment in line]
    if len(hits) != 1:
        raise ValueError(f"{source} matched {len(hits)} lines, expected one")
    return f"{path}:{hits[0]} {fragment}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", nargs="?", choices=TASKS)
    parser.add_argument("--test", action="store_true", help="run the selected tests")
    args = parser.parse_args()
    if not args.task:
        if args.test:
            parser.error("--test requires a task")
        print(" ".join(TASKS))
        return 0
    task = TASKS[args.task]
    command = ["-m", "pytest", "-q", *task.tests]
    if args.test:
        with TemporaryDirectory(prefix="aqua-") as scratch:
            env = {**os.environ, "AQUA_APP_DATA_DIR": scratch}
            return subprocess.call([sys.executable, *command], cwd=ROOT, env=env)
    for source in task.sources:
        print(locate(source))
    print("python", *command)
    return 0


if __name__ == "__main__":
    sys.exit(main())
