"""Synthetic examples for the fixed-slot priority order."""

import pytest

from solvers.python_cpsat.engine.data_loader import Class, HistoricalPairing
from solvers.python_cpsat.engine.fixed_class_workflow import (
    compatibility_pass_fixed_rosters, continuity_pass_fixed_rosters,
)
from solvers.python_cpsat.engine.tests.test_explainability import (
    MockDataLoader, _make_instructor, _make_swimmer,
)


class Scores:
    def __init__(self, values):
        self.values = values

    def score_match_value(self, swimmer, instructor, *args):
        return self.values.get((swimmer.swimmer_id, instructor.instructor_id), 70)

    def score_pair_match(self, a, b, instructor, *args):
        x, y = (self.score_match_value(s, instructor) for s in (a, b))
        return (x + y) / 2, x, y


def solve(groups, claims, scores=None, *, reverse=False, private=(), evidence=None, pool=("A", "B")):
    singles, pairs = [], []
    for cid, members in groups.items():
        ids = members[::-1] if reverse else members
        booking = Class(cid, "Mon", "16:00", "16:30", None, *ids,
                        booking_type="private" if cid in private else "")
        target = singles if len(ids) == 1 else pairs
        target.append((booking, *map(_make_swimmer, ids)))
    staff = list(map(_make_instructor, pool))
    history = [HistoricalPairing(sid, iid, "Term", n) for sid, (iid, n) in claims.items()]
    if reverse:
        singles.reverse()
        pairs.reverse()
        history.reverse()
        staff.reverse()
    plan = continuity_pass_fixed_rosters(singles, pairs, staff, history, evidence=evidence)
    result = compatibility_pass_fixed_rosters(singles, pairs, staff, Scores(scores or {}),
                                              MockDataLoader(), plan=plan)
    return {m["class_id"]: m for m in result}, plan


@pytest.mark.parametrize("reverse", [False, True])
def test_global_order_beats_claim_sum(reverse):
    # Edge P-A conflicts with P-B and Q-A. Both bookings can always be staffed.
    matches, plan = solve({"P": "12", "Q": "3"},
                          {"1": ("A", 20), "2": ("B", 19), "3": ("A", 18)}, reverse=reverse)
    assert matches["P"]["instructor_id"] == "A"
    assert matches["P"]["num_sessions"] == 20
    assert matches["P"]["returning_swimmers"] == ["1"]
    assert matches["Q"]["instructor_id"] == "B"
    assert plan.disputed == {"2", "3"}


@pytest.mark.parametrize("reverse", [False, True])
def test_different_regular_instructors(reverse):
    matches, plan = solve({"P": "12"}, {"1": ("A", 20), "2": ("B", 10)},
                          {("1", "A"): 85, ("2", "A"): 50, ("1", "B"): 75, ("2", "B"): 95},
                          reverse=reverse)
    assert matches["P"]["instructor_id"] == "A"
    assert plan.disputed == {"2"}


def test_equal_private_claims_use_whole_slot_scores():
    matches, plan = solve({"P": "1", "Q": "2"}, {"1": ("A", 10), "2": ("A", 10)},
                          {("1", "A"): 95, ("1", "B"): 90, ("2", "A"): 85, ("2", "B"): 40},
                          private=("P", "Q"))
    assert matches["Q"]["instructor_id"] == "A"
    assert plan.disputed == {"1"}


def test_no_private_priority_without_type_and_comparable_evidence():
    groups = {"P": "1", "Q": "23"}
    claims = {"1": ("A", 10), "2": ("A", 10)}
    scores = {("1", "A"): 5, ("1", "B"): 99}
    matches, _ = solve(groups, claims, scores)
    assert matches["Q"]["instructor_id"] == "A"
    evidence = {"1": {"counts": {"scheduled": 12, "actual": 2}}, "2": {"counts": {"scheduled": 9}}}
    matches, _ = solve(groups, claims, scores, evidence=evidence)
    assert matches["P"]["history_measure"] == "scheduled"
    assert matches["P"]["num_sessions"] == 12
    evidence["2"]["counts"]["actual"] = 3
    matches, _ = solve(groups, claims, scores, evidence=evidence)
    assert matches["Q"]["history_measure"] == "actual"
    del evidence["1"]["counts"]["actual"]
    del evidence["2"]["counts"]["scheduled"]
    matches, plan = solve(groups, claims, scores, evidence=evidence)
    assert not plan.ranks
    assert all(m["match_type"] == "compatibility" for m in matches.values())
    assert plan.flags == {sid: ["insufficient_teaching_history"] for sid in ("1", "2")}


def test_an_additional_claim_wins_after_an_equal_prefix():
    matches, _ = solve({"P": "1", "Q": "2"},
                       {"1": ("A", 20), "2": ("B", 1)},
                       {("2", "B"): 10, ("2", "C"): 95}, pool=("A", "B", "C"))
    assert [matches[key]["instructor_id"] for key in ("P", "Q")] == ["A", "B"]


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("reason", ["unavailable", "locked", "exclusion", "qualification"])
def test_partial_claim_never_bypasses_other_partner_or_lock(reverse, reason):
    returning, partner = _make_swimmer("01"), _make_swimmer("02")
    staff = [_make_instructor("A"), _make_instructor("B")]
    if reason in ("unavailable", "locked"):
        staff.pop(0)
    elif reason == "qualification":
        partner.has_special_needs = True
        staff[0].can_teach_adapted = False
    else:
        partner.notes = "never IA Test"
    members = [partner, returning] if reverse else [returning, partner]
    booking = Class("01", "Mon", "16:00", "16:30", None, *(s.swimmer_id for s in members))
    pairs = [(booking, *members)]
    plan = continuity_pass_fixed_rosters([], pairs, staff, [HistoricalPairing("01", "A", "Term", 30)],
                                         locked={"A"} if reason == "locked" else set())
    matches = compatibility_pass_fixed_rosters([], pairs, staff, Scores({("01", "A"): 100}),
                                              MockDataLoader(), plan=plan)
    assert not plan.ranks
    assert matches[0]["instructor_id"] == "B"
    expected = {"locked": "continuity_locked", "unavailable": "continuity_unavailable",
                "exclusion": "continuity_excluded", "qualification": "continuity_blocked_by_adapted_capability"}
    assert expected[reason] in plan.flags["02" if reason == "qualification" else "01"]
