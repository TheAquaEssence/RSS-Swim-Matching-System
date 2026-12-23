"""Minimum-cost flow against exhaustive enumeration and the CP-SAT baseline."""

import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from data_generation.slot_cases import KINDS, make_slot, solve
from solvers.python_cpsat.engine.slot_flow import OPEN, FlowSolver, Slot, value
from solvers.python_cpsat.engine.tests.slot_oracle import optimal_assignments


@pytest.mark.parametrize("optimizer", ["flow", "cp_sat"])
@pytest.mark.parametrize("kind", KINDS)
def test_every_priority_matches_exhaustive_enumeration(kind, optimizer):
    for seed in range(40 if optimizer == "flow" else 12):
        case = make_slot(kind, 2 + seed % 4, seed)
        matches, plan = solve(case, optimizer)
        assignment = {cid: m["instructor_id"] for cid, m in matches.items()}
        outcomes, expected = optimal_assignments(case)
        assert assignment in outcomes, (kind, seed)
        assert plan.ranks == expected["ranks"], (kind, seed)
        assert set(plan.shortage.get("affected", ())) == expected["tied"], (kind, seed)
        if kind == "incomplete_traits":
            # Stand-ins steer the comparison but never reach a reported score.
            real = [m[k] for m in matches.values() for k in
                    (("swimmer_1_score", "swimmer_2_score") if m["type"] == "pair" else ("compatibility_score",))]
            real = [v for v in [*real, *(k["compatibility_score"] for k in case.kept)] if v is not None]
            if plan.quality:
                assert plan.quality["assessed_count"] == len(real)
                assert plan.quality["minimum"] == min(real)
            else:
                assert all(m["compatibility_score"] is None for m in matches.values())
        elif "maximum" in expected:
            scale = expected["assessed"] * 100
            assert plan.quality["assessed_count"] == expected["assessed"]
            assert plan.quality["maximum_average"] == expected["maximum"] / scale
            assert plan.quality["average"] == expected["total"] / scale
            assert plan.quality["minimum"] == expected["minimum"] / 100
        else:
            assert not plan.quality


def test_missing_traits_neither_win_nor_lose_a_booking():
    """The instructor without a score ranks at the booking's average, never at zero or full marks."""
    for others, chosen in (((90, 40), "0001"), ((66, 64), "0001")):
        case = make_slot("no_history", 1, 0, staff=3)
        case.singles, case.pairs, case.kept = [(case.singles or case.pairs)[0][:2]], [], []
        swimmer = case.singles[0][1]
        swimmer.swimmer_type_id, swimmer.age, swimmer.has_special_needs = "1", 8, False
        case.singles[0][0].swimmer_2_id = None
        case.staff[2].primary_color_id = None
        for coach, score in zip(case.staff, (*others, 100)):
            case.scores[swimmer.swimmer_id, coach.instructor_id] = score
        for optimizer in ("flow", "cp_sat"):
            (match,), plan = (lambda r: (r[0].values(), r[1]))(solve(case, optimizer))
            assert match["instructor_id"] == chosen
        case.staff = [case.staff[2]]
        (match,), plan = (lambda r: (r[0].values(), r[1]))(solve(case, "flow"))
        assert match["compatibility_score"] is None and not plan.quality


def _every_match(allowed):
    matches = [[]]
    for row in allowed:
        options = [OPEN, *map(int, np.flatnonzero(row))]
        matches = [[*m, i] for m in matches for i in options if i == OPEN or i not in m]
    return [np.array(m) for m in matches]


def test_each_flow_operation_matches_enumeration():
    rng = np.random.default_rng(137)
    for _ in range(150):
        allowed = rng.random((4, rng.integers(3, 6))) < 0.7
        first, second = (rng.integers(0, 4, allowed.shape) for _ in range(2))
        flow = FlowSolver()
        match = flow.solve(Slot.of(allowed), first)
        slot = flow.optimal(Slot.of(allowed), first, match)
        every = _every_match(allowed)
        best = max(value(m, first) for m in every)
        every = [m for m in every if value(m, first) == best]
        # The narrowed slot contains exactly the optimal assignments.
        kept = [m for m in _every_match(slot.allowed)
                if (m[slot.required] != OPEN).all() and set(np.flatnonzero(slot.staffed)) <= set(m)]
        assert sorted(map(tuple, kept)) == sorted(map(tuple, every))
        match = flow.solve(slot, second)
        assert value(match, second) == max(value(m, second) for m in every)
        assert flow.varying(slot, match).tolist() == [
            len({m[b] == OPEN for m in every}) == 2 for b in range(4)]
        for b in range(4):
            totals, possible = flow.forced(slot, second, match, b)
            for i in range(allowed.shape[1]):
                forced = [value(m, second) for m in every if m[b] == i]
                assert possible[i] == bool(forced)
                assert not forced or totals[i] == max(forced)
                assert (flow.solve(slot.force(b, i), second) is not None) == bool(forced)


def test_shared_bound_is_exact_when_one_flow_is_not():
    # The bound cuts between two flow optima, so the exact answer needs more
    # than one weighted flow. Compare every count and total by enumeration.
    rng = np.random.default_rng(14)
    solves = []
    for _ in range(250):
        size = int(rng.integers(4, 7))
        total = rng.integers(0, 40, (size, size))
        preferred = rng.random((size, size)) < 0.45
        slot = Slot.of(np.ones((size, size), bool)).select(np.ones(size, bool), np.zeros(size, bool))
        flow = FlowSolver()
        start = flow.solve(slot, total)
        bound = value(start, total) - int(rng.integers(0, 60))
        flow.solves = 0
        found = flow.best_with_most(slot, total, preferred, bound, start)
        solves.append(flow.solves)
        expected = max((value(m, preferred), value(m, total)) for m in _every_match(slot.allowed)
                       if (m != OPEN).all() and value(m, total) >= bound)
        assert (value(found, preferred), value(found, total)) == expected
    assert max(solves) > 8  # Branching was exercised.


def test_optimality_check_rejects_a_suboptimal_match():
    slot = Slot.of(np.ones((2, 2), bool))
    weights = np.array([[9, 1], [1, 9]])
    with pytest.raises(RuntimeError, match="not optimal"):
        FlowSolver().optimal(slot, weights, np.array([1, 0]))


def test_conflicting_history_units_match_enumeration():
    # Adapted bookings leave too few staff for separate claims recorded in
    # unlike units. The affected groups need a shared unit or no priority.
    merged = 0
    for seed in range(60):
        case = make_slot("unlike_history", 5, seed)
        matches, plan = solve(case, "flow")
        outcomes, expected = optimal_assignments(case)
        assert {cid: m["instructor_id"] for cid, m in matches.items()} in outcomes, seed
        assert plan.ranks == expected["ranks"], seed
        baseline, baseline_plan = solve(case, "cp_sat")
        assert plan.ranks == baseline_plan.ranks and plan.measures == baseline_plan.measures, seed
        unavailable = [sid for sid, codes in plan.flags.items() if "insufficient_teaching_history" in codes]
        assert sorted(unavailable) == sorted(
            sid for sid, codes in baseline_plan.flags.items() if "insufficient_teaching_history" in codes)
        merged += bool(unavailable)
    assert merged > 5


def test_result_does_not_depend_on_input_order():
    for kind in KINDS:
        case = make_slot(kind, 8, 3)
        first, first_plan = solve(case, "flow")
        for rows in (case.singles, case.pairs, case.staff, case.history):
            rows.reverse()
        second, second_plan = solve(case, "flow")
        assert {c: m["instructor_id"] for c, m in first.items()} == {
            c: m["instructor_id"] for c, m in second.items()}
        assert first_plan.quality == second_plan.quality
        assert first_plan.reasons == second_plan.reasons
        assert first_plan.shortage == second_plan.shortage


def test_time_limit_fails_instead_of_returning_an_unproven_result():
    with pytest.raises(RuntimeError, match="within the time limit"):
        solve(make_slot("full", 6, 1), "flow", max_time_seconds=1e-9)


def test_unknown_optimizer_is_rejected():
    with pytest.raises(ValueError, match="Unknown fixed-slot optimizer"):
        solve(make_slot("full", 2, 1), "greedy")


def test_the_comparison_script_runs_both_optimizers():
    script = Path(__file__).resolve().parents[4] / "scripts" / "compare_slot_optimizers.py"
    done = subprocess.run([sys.executable, str(script), "--sizes", "4", "--seeds", "1", "--repeats", "1", "--kinds", "full"],
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]
