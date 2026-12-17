from collections import defaultdict
from dataclasses import asdict
from itertools import product
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from ortools.sat.python import cp_model

from backend.services.assignment_choice import validate_kept
from core.roster_scope import InputValidationError
from frontend.xai_dashboard.what_if import WhatIfEngine
from solvers.python_cpsat.engine.config import AGE_THRESHOLDS
from solvers.python_cpsat.engine.data_loader import Class, HistoricalPairing, Instructor, Swimmer
from solvers.python_cpsat.engine.fixed_class_workflow import (
    _pair_candidate_is_feasible,
    continuity_pass_fixed_rosters,
    preassigned_pass_fixed_rosters,
)
from solvers.python_cpsat.engine.hard_constraints import instructor_qualification_violations
from solvers.python_cpsat.engine.phase1_continuity import _continuity_hc_check, _hc_allows
from solvers.python_cpsat.engine.phase2_cpsat import _build_model
from solvers.python_cpsat.engine.phase3_explainability import _count_eligible_instructors
from solvers.python_cpsat.solver_wrapper import _get_unassigned_reason


SOURCE_DIR = Path(__file__).resolve().parents[2] / "data" / "source"


@pytest.fixture(scope="module")
def dashboard():
    return WhatIfEngine(SimpleNamespace(matches=[{"instructor_id": "010"}]))


@pytest.mark.parametrize(
    "age, partner_age, age_requirement, thresholds",
    [
        (2.49, 3, "baby", {}),
        (2.5, 3, None, {}),
        (17.99, 17, None, {}),
        (18, 17, "adult", {}),
        pytest.param(2.5, 3, "baby", {"baby_max": 2.75}, id="configured-baby-threshold"),
        pytest.param(17.99, 17, "adult", {"adult_min": 17.75}, id="configured-adult-threshold"),
    ],
)
@pytest.mark.parametrize("needs_adapted", [False, True])
@pytest.mark.parametrize("capabilities", list(product([False, True], repeat=3)))
@pytest.mark.parametrize("reverse", [False, True], ids=["first-member", "second-member"])
def test_pair_qualification_decisions(
    tmp_path, monkeypatch, dashboard, age, partner_age, age_requirement, thresholds,
    needs_adapted, capabilities, reverse,
):
    for name, value in thresholds.items():
        monkeypatch.setitem(AGE_THRESHOLDS, name, value)

    babies, adults, adapted = capabilities
    expected_age_gap = (age_requirement == "baby" and not babies) or (age_requirement == "adult" and not adults)
    expected_adapted_gap = needs_adapted and not adapted
    eligible = not (expected_age_gap or expected_adapted_gap)

    swimmer = Swimmer("001", "First", "Swimmer", 1, 3, age, needs_adapted, "")
    partner = Swimmer("002", "Second", "Swimmer", 1, 3, partner_age, False, "")
    members = (partner, swimmer) if reverse else (swimmer, partner)
    instructor = Instructor("010", "Test", "Coach", 1, 2, 1, 2, False, False, babies, adults, adapted)
    booking = Class("020", "Wednesday", "18:30", "19:00", "010", *(s.swimmer_id for s in members))
    pair = (booking, *members)

    swimmers_csv = tmp_path / "swimmers.csv"
    instructors_csv = tmp_path / "instructors.csv"
    pd.DataFrame([asdict(member) for member in members]).to_csv(swimmers_csv, index=False)
    pd.DataFrame([asdict(instructor)]).to_csv(instructors_csv, index=False)
    keep_args = (
        pd.DataFrame([asdict(booking)]), str(swimmers_csv), str(instructors_csv),
        (str(SOURCE_DIR / "personality_colors.csv"), str(SOURCE_DIR / "instructor_styles.csv")),
    )
    if eligible:
        validate_kept(*keep_args)
    else:
        with pytest.raises(InputValidationError, match="swimmer 001: required teaching qualification is missing"):
            validate_kept(*keep_args)

    preassigned, _, unmatched_pairs, _ = preassigned_pass_fixed_rosters([], [pair], [instructor])
    assert bool(preassigned) is eligible
    assert unmatched_pairs == ([] if eligible else [pair])
    assert _pair_candidate_is_feasible(*members, instructor) is eligible
    expected_codes = ["HC-2"] if expected_adapted_gap else []
    if expected_age_gap:
        expected_codes.append("HC-3")
    assert instructor_qualification_violations(swimmer, instructor) == tuple(expected_codes)

    assert _hc_allows(swimmer, instructor) is eligible
    assert _count_eligible_instructors(swimmer, [instructor]) == int(eligible)
    reason = "No instructor capacity remaining"
    if not eligible:
        reason = f"No {'adapted' if needs_adapted else age_requirement}-capable instructor available"
    assert _get_unassigned_reason(swimmer, [instructor]) == reason

    for individuals, pairs in (([swimmer], []), ([], [members])):
        model, _, _ = _build_model(individuals, pairs, [instructor], defaultdict(lambda: 100))
        solver = cp_model.CpSolver()
        assert solver.Solve(model) == cp_model.OPTIMAL
        assert bool(solver.ObjectiveValue()) is eligible

    history = [HistoricalPairing(member.swimmer_id, instructor.instructor_id, "Prior", 2) for member in members]
    continuity, _, unmatched_pairs, _, _, flags = continuity_pass_fixed_rosters([], [pair], [instructor], history)
    assert bool(continuity) is eligible
    assert unmatched_pairs == ([] if eligible else [pair])
    assert _continuity_hc_check(swimmer, instructor) == (eligible, flags.get("001", []))
    if expected_age_gap:
        assert flags == {"001": [f"continuity_blocked_by_{age_requirement}_capability"]}
    elif expected_adapted_gap:
        assert flags == {"001": ["continuity_blocked_by_adapted_capability"]}
    else:
        assert flags == {}

    expected_blockers = ["adapted"] if expected_adapted_gap else []
    if expected_age_gap:
        expected_blockers.append("babies" if age_requirement == "baby" else "adults")
    expected_blockers.append("instructor already assigned to another group")
    assert dashboard.replacement_blocks([asdict(member) for member in members], asdict(instructor)) == expected_blockers


@pytest.mark.parametrize(
    "age, needs_adapted, baby_capability, expected",
    [
        (2.49, True, None, ["missing instructor qualifications", "adapted"]),
        (2.49, None, False, ["missing swimmer information", "babies"]),
        (None, True, False, ["adapted", "missing swimmer age"]),
    ],
)
def test_replacement_distinguishes_incomplete_fields_from_confirmed_gaps(
    dashboard, age, needs_adapted, baby_capability, expected,
):
    swimmer = dict(age=age, has_special_needs=needs_adapted, skill_level=3, swimmer_type_id=1)
    instructor = dict(can_teach_babies=baby_capability, can_teach_adults=True, can_teach_adapted=False)
    assert dashboard.check_constraints(swimmer, instructor) == expected
