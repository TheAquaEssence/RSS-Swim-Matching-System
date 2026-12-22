"""Synthetic fixed-slot decisions, including missing assessments."""

import pytest

from solvers.python_cpsat.engine.config import CPSAT
from solvers.python_cpsat.engine.data_loader import Class
from solvers.python_cpsat.engine.fixed_class_workflow import (
    compatibility_pass_fixed_rosters,
    continuity_pass_fixed_rosters,
)
from solvers.python_cpsat.engine.tests.test_explainability import (
    MockDataLoader,
    _make_instructor,
    _make_swimmer,
)
from solvers.python_cpsat.engine.tests.test_slot_continuity import Scores


@pytest.fixture(autouse=True, params=["flow", "cp_sat"])
def optimizer(request, monkeypatch):
    """Hold the flow and its CP-SAT baseline to the same examples."""
    monkeypatch.setitem(CPSAT, "fixed_optimizer", request.param)


def slot(
    groups, scores, *, pool="AB", unknown="", term="Spring", evidence=None, locked=()
):
    singles, pairs = [], []
    for cid, ids in groups.items():
        row = Class(cid, "Mon", "16:00", "16:30", None, *ids, session=term)
        members = [_make_swimmer(s, 8 if s in unknown else 1) for s in ids]
        (pairs if len(ids) == 2 else singles).append((row, *members))
    staff = list(map(_make_instructor, pool))
    plan = continuity_pass_fixed_rosters(singles, pairs, staff, [], evidence=evidence)
    result = compatibility_pass_fixed_rosters(
        singles, pairs, staff, Scores(scores), MockDataLoader(), plan=plan, kept=locked
    )
    return {m["class_id"]: m for m in result}, plan


@pytest.mark.parametrize("term", ["Spring", "Fall", ""])
def test_shortage_before_assessment(term):
    groups = {"01": "1", "02": "2", "03": "3"}
    result, plan = slot(groups, {}, term=term)
    assert len(result) == 2
    assert set(plan.shortage["affected"]) == set(groups)
    assert plan.shortage["term"] == (term or None)
    (omitted,) = plan.shortage["open"]
    scores = {(groups[omitted], i): 100 for i in "AB"}
    again, _ = slot(
        dict(reversed(groups.items())), scores, pool="BA", unknown="1", term=term
    )
    assert again.keys() == result.keys()


@pytest.mark.parametrize("ids", ["12", "21"])
@pytest.mark.parametrize(
    "unknown,expected", [("", 62.07), ("1", 45), ("2", 100), ("12", None)]
)
def test_pair_weight(ids, unknown, expected):
    from solvers.python_cpsat.engine.booking_scores import score_summary

    result, _ = slot(
        {"P": ids}, {("1", "A"): 100, ("2", "A"): 45}, pool="A", unknown=unknown
    )
    assert result["P"]["compatibility_score"] == expected
    assert score_summary(result.values()) == dict(
        assessed_swimmers=2 - len(unknown),
        unassessed_swimmers=len(unknown),
        average_compatibility=expected,
    )


def test_weighted_and_balanced():
    result, _ = slot(
        {"P": "12", "Q": "3"},
        {
            ("1", "A"): 80,
            ("2", "A"): 80,
            ("3", "B"): 70,
            ("1", "B"): 60,
            ("2", "B"): 60,
            ("3", "A"): 100,
        },
    )
    assert result["P"]["instructor_id"] == "A"
    result, _ = slot(
        {"P": "12"}, {("1", "A"): 100, ("2", "A"): 45, ("1", "B"): 72, ("2", "B"): 72}
    )
    assert result["P"]["instructor_id"] == "B"
    result, _ = slot({"P": "12"}, {("1", "A"): 0}, unknown="2", pool="A")
    assert result["P"]["compatibility_score"] == 0


@pytest.mark.parametrize("loss,choice", [(2, "B"), (2.01, "A")])
def test_exact_fairness_budget(loss, choice):
    result, plan = slot(
        {"P": "1", "Q": "2"},
        {("1", "A"): 100, ("2", "B"): 50, ("1", "B"): 75 - loss, ("2", "A"): 75 - loss},
    )
    assert result["P"]["instructor_id"] == choice
    assert plan.quality["maximum_average"] == 75
    assert bool(plan.reasons) == (loss == 2)


def test_balanced_three_cycle():
    scores = {(s, i): 0 for s in "123" for i in "ABC"}
    scores.update(
        {
            ("1", "A"): 100,
            ("2", "B"): 100,
            ("3", "C"): 30,
            ("1", "B"): 75,
            ("2", "C"): 75,
            ("3", "A"): 75,
        }
    )
    result, plan = slot(dict(zip("PQR", "123")), scores, pool="ABC")
    assert [m["compatibility_score"] for m in result.values()] == [75] * 3
    assert plan.quality["minimum"] == 75
    assert plan.quality["original_minimum"] == 30
    assert all(m["decision_reasons"][0]["code"] == "fairness" for m in result.values())


@pytest.mark.parametrize("gap,choice", [(5, "B"), (5.01, "A"), (6, "A")])
def test_familiarity_after_minimum(gap, choice):
    result, _ = slot(
        {"P": "1", "Q": "2"},
        {("1", "A"): 95, ("1", "B"): 95 - gap, ("2", "A"): 70, ("2", "B"): 70},
        evidence={"1": {"familiar": ["B"]}},
        locked=[dict(type="individual", compatibility_score=60)],
    )
    assert result["P"]["instructor_id"] == choice
    if choice == "B":
        (reason,) = result["P"]["decision_reasons"]
        assert reason == dict(
            code="familiarity",
            instructor_id="B",
            alternative_instructor_id="A",
            score=90,
            alternative_score=95,
            gap=5,
            threshold=5,
        )


@pytest.mark.parametrize("gap", [1, 5])
def test_familiarity_cannot_override_priorities(gap):
    result, _ = slot(
        {"P": "1"},
        {("1", "A"): 95, ("1", "B"): 95 - gap},
        evidence={"1": {"familiar": ["B"]}},
    )
    assert result["P"]["instructor_id"] == "A"


@pytest.mark.parametrize("unknown", ["", "2", "1234"])
def test_enumerated_oracle(unknown):
    from itertools import permutations
    from random import Random

    rng = Random(87)
    for _ in range(12):
        values = {(s, i): rng.randrange(40, 101) for s in "1234" for i in "ABC"}
        groups = {"P": "12", "Q": "3", "R": "4"}
        # Independent enumeration with a protected, measured assignment.
        outcomes = []
        for order in permutations("ABC"):
            individual = [55]
            weighted = 5500
            for ids, iid in zip(groups.values(), order):
                known = [values[s, iid] for s in ids if s not in unknown]
                individual.extend(known)
                if len(known) == 2:
                    weighted += 2 * round(200 * known[0] * known[1] / sum(known))
                elif known:
                    weighted += 100 * known[0]
            outcomes.append((weighted, min(individual), order))
        maximum = max(o[0] for o in outcomes)
        feasible = [o for o in outcomes if maximum - o[0] <= 200 * (5 - len(unknown))]
        fair = [o for o in feasible if o[1] == max(f[1] for f in feasible)]
        top = max(values["3", o[2][1]] for o in fair)
        familiar = [
            o
            for o in fair
            if o[2][1] == "B" and "3" not in unknown and top - values["3", "B"] <= 5
        ]
        result, _ = slot(
            groups,
            values,
            pool="ABC",
            unknown=unknown,
            evidence={"3": {"familiar": ["B"]}},
            locked=[dict(type="individual", compatibility_score=55)],
        )
        assert tuple(result[c]["instructor_id"] for c in groups) in [
            o[2] for o in familiar or fair
        ]
        if unknown == "1234":
            assert all("decision_reasons" not in m for m in result.values())


def test_weakest_individual_is_not_pair_average():
    # The maximum has a higher harmonic mean but a weaker partner.
    result, plan = slot(
        {"P": "12"}, {("1", "A"): 95, ("2", "A"): 45, ("1", "B"): 60, ("2", "B"): 60}
    )
    assert result["P"]["instructor_id"] == "B"
    assert plan.quality["original_minimum"] == 45
    assert plan.quality["minimum"] == 60


def test_familiarity_cannot_stack_against_an_intermediate_score():
    result, plan = slot(
        {"P": "1"},
        {("1", "A"): 95, ("1", "B"): 92, ("1", "C"): 89},
        pool="ABC",
        evidence={"1": {"familiar": ["C"]}},
        locked=[dict(type="pair", compatibility_score=55)],
    )
    assert result["P"]["instructor_id"] == "A"
    assert not plan.reasons


def test_familiar_at_equal_score_has_a_distinct_comparator():
    groups = {"P": "1"}
    first, _ = slot(groups, {})
    other = (set("AB") - {first["P"]["instructor_id"]}).pop()
    result, _ = slot(groups, {}, evidence={"1": {"familiar": [other]}})
    (reason,) = result["P"]["decision_reasons"]
    assert reason["instructor_id"] == other
    assert reason["alternative_instructor_id"] != other
    assert reason["gap"] == 0


def test_large_equal_shortage_preserves_every_candidate():
    groups = {f"{i:03}": [f"s{i}"] for i in range(40)}
    pool = [f"i{i}" for i in range(39)]
    result, plan = slot(
        groups, {}, pool=pool, unknown={ids[0] for ids in groups.values()}
    )
    assert len(result) == 39
    assert set(plan.shortage["affected"]) == set(groups)


def test_shortage_does_not_label_forced_bookings_as_tied():
    from solvers.python_cpsat.engine.tests.test_slot_continuity import solve

    groups = {"A": "1", "B": "2", "C": "3", "D": "4"}
    result, plan = solve(groups, {"1": ("A", 20), "2": ("A", 10)}, pool="AB")
    assert result["A"]["instructor_id"] == "A"
    assert set(plan.shortage["affected"]) == {"B", "C", "D"}
    assert "shortage" not in result["A"]
