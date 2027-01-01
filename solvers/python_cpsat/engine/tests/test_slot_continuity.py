"""Synthetic examples for the fixed-slot priority order."""

import pytest

from data_generation.slot_cases import make_slot, solve as solve_case
from solvers.python_cpsat.engine.config import CPSAT
from solvers.python_cpsat.engine.data_loader import Class, HistoricalPairing
from solvers.python_cpsat.engine.fixed_class_workflow import (
    compatibility_pass_fixed_rosters, continuity_pass_fixed_rosters,
)
from solvers.python_cpsat.engine.tests.slot_oracle import _enumerate, _legal
from solvers.python_cpsat.engine.tests.test_explainability import (
    MockDataLoader, _make_instructor, _make_swimmer,
)


@pytest.fixture(autouse=True, params=["flow", "cp_sat"])
def optimizer(request, monkeypatch):
    """Hold the flow and its CP-SAT baseline to the same examples."""
    monkeypatch.setitem(CPSAT, "fixed_optimizer", request.param)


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
@pytest.mark.parametrize("reason", ["unavailable", "locked", "qualification"])
def test_partial_claim_never_bypasses_other_partner_or_lock(reverse, reason):
    returning, partner = _make_swimmer("01"), _make_swimmer("02")
    staff = [_make_instructor("A"), _make_instructor("B")]
    if reason in ("unavailable", "locked"):
        staff.pop(0)
    else:
        partner.has_special_needs = True
        staff[0].can_teach_adapted = False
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
                "qualification": "continuity_blocked_by_adapted_capability"}
    assert expected[reason] in plan.flags["02" if reason == "qualification" else "01"]


def slot(needs, history=(), evidence=None, *, reverse=False, adapted="A", pool="AB", scores=None):
    """Private bookings named by swimmer. Those in ``needs`` require an ``adapted`` instructor."""
    singles = [(Class(s, "Mon", "16:00", "16:30", None, s, session="Fall"), _make_swimmer(s)) for s in needs]
    for _, swimmer in singles:
        swimmer.has_special_needs = needs[swimmer.swimmer_id]
    staff = list(map(_make_instructor, pool))
    for instructor in staff:
        instructor.can_teach_adapted = instructor.instructor_id in adapted
    if reverse:
        singles.reverse()
        staff.reverse()
    pairings = [HistoricalPairing(s, i, "Term", n) for s, i, n in history]
    plan = continuity_pass_fixed_rosters(singles, [], staff, pairings, evidence=evidence)
    result = compatibility_pass_fixed_rosters(singles, [], staff, Scores(scores or {}), MockDataLoader(), plan=plan)
    return {m["class_id"]: m["instructor_id"] for m in result}, plan, {m["class_id"]: m for m in result}


def backups(**counts):
    return {"backups": {iid: {"counts": {"estimated": n}, "last": last} for iid, (n, last) in counts.items()}}


@pytest.mark.parametrize("reverse", [False, True])
def test_a_protected_instructor_is_not_moved_to_cover_another_booking(reverse):
    # Emily can swim with either instructor. James needs Alice.
    chosen, plan, _ = slot({"emily": False, "james": True}, [("emily", "A", 1)], reverse=reverse)
    assert chosen == {"emily": "A"} and not plan.flags
    assert plan.swaps == {"james": dict(instructor_id="A", class_id="emily", swimmers=["emily"],
                                        replacement_id="B", moves={"emily": "B"}, gain=1)}


@pytest.mark.parametrize("reverse", [False, True])
def test_a_backup_gives_way_to_coverage(reverse):
    evidence = {"emily": backups(A=(20, "2025-06-01"))}
    chosen, plan, _ = slot({"emily": False, "james": True}, evidence=evidence, reverse=reverse)
    assert chosen == {"emily": "B", "james": "A"} and not plan.swaps
    assert plan.flags == {"emily": ["continuity_displaced_for_coverage"]}
    # With enough staff the backup beats any compatibility score.
    chosen, plan, matches = slot({"emily": False}, evidence=evidence, scores={("emily", "A"): 5, ("emily", "B"): 99})
    assert chosen == {"emily": "A"} and not plan.flags
    assert (matches["emily"]["match_type"], matches["emily"]["backup"], matches["emily"]["num_sessions"]) == (
        "continuity", True, 20)


def test_the_backup_with_most_lessons_steps_in_and_recency_settles_a_tie():
    past = backups(B=(8, "2024-06-01"), C=(20, "2023-06-01"), D=(20, "2025-06-01"))
    scores = {("1", "C"): 95, ("1", "D"): 10}
    # The protected instructor is not in this pool.
    chosen, plan, _ = slot({"1": False}, [("1", "A", 3)], {"1": past}, pool="BCD", scores=scores)
    assert chosen == {"1": "D"} and plan.flags == {"1": ["continuity_unavailable"]}
    assert slot({"1": False}, [("1", "A", 3)], {"1": past}, pool="BC", scores=scores)[0] == {"1": "C"}
    # A short protected relationship still beats a long backup.
    assert slot({"1": False}, [("1", "A", 3)], {"1": past}, pool="ABCD", scores=scores)[0] == {"1": "A"}


def test_the_loser_of_a_protected_contest_tries_its_backups():
    chosen, plan, _ = slot({"1": False, "2": False}, [("1", "A", 9), ("2", "A", 4)],
                           {"2": backups(C=(2, ""))}, pool="ABC", scores={("2", "B"): 99, ("2", "C"): 1})
    assert chosen == {"1": "A", "2": "C"} and plan.disputed == {"2"}


def test_a_protected_claim_beats_another_swimmers_stronger_backup():
    chosen, plan, _ = slot({"1": False, "2": False}, [("1", "A", 1)], {"2": backups(A=(50, "2026-01-01"))})
    assert chosen == {"1": "A", "2": "B"}
    # The loss is not blamed on coverage.
    assert not plan.flags


def test_unlike_claims_only_need_a_shared_measure_when_they_compete():
    evidence = {"1": {"counts": {"actual": 2}}, "2": {"counts": {"scheduled": 9}}}
    chosen, plan, _ = slot({"1": False, "2": False, "3": True}, [("1", "A", 2), ("2", "B", 9)], evidence,
                           adapted="AB", pool="ABC")
    assert chosen == {"1": "A", "2": "B"}
    assert plan.measures == {("1", "A"): "actual", ("2", "B"): "scheduled"}
    # Moving the shorter relationship is offered first.
    assert plan.swaps["3"]["class_id"] == "1"


def test_a_swap_may_need_a_chain_or_may_not_exist():
    # Only C can take over from A, and C's booking can move on to D.
    needs = {"1": True, "2": False, "3": True}
    scores = {("2", "C"): 99}
    chosen, plan, _ = slot(needs, [("1", "A", 5)], adapted="AC", pool="ACD", scores=scores)
    assert set(chosen) == {"1", "2", "3"}  # Coverage already moves unprotected bookings.
    chosen, plan, _ = slot(needs, [("1", "A", 5), ("2", "C", 5)], adapted="AC", pool="ACD")
    assert chosen == {"1": "A", "2": "C"}
    assert plan.swaps["3"]["instructor_id"] == "C" and plan.swaps["3"]["moves"] == {"2": "D"}
    # B is idle but cannot teach either adapted booking.
    chosen, plan, _ = slot({"1": True, "3": True}, [("1", "A", 5)])
    assert chosen == {"1": "A"} and plan.swaps == {"3": None}
    # Nobody is left to take over.
    assert slot({"1": False, "3": True}, [("1", "A", 5)], pool="A")[1].swaps == {"3": None}


@pytest.mark.parametrize("kind", ["ordinary", "full", "unlike_history"])
def test_every_offered_swap_is_real_and_none_is_missed(kind):
    offered = missing = 0
    for seed in range(60):
        case = make_slot(kind, 3 + seed % 3, seed)
        matches, plan = solve_case(case, CPSAT["fixed_optimizer"])
        chosen = {cid: m["instructor_id"] for cid, m in matches.items()}
        legal = {cid: [c.instructor_id for c in case.staff if _legal(members, c)]
                 for cid, members in case.groups.items()}
        held = {cid: iid for cid, iid in chosen.items() if (cid, iid) in plan.ranks}
        for cid, swap in plan.swaps.items():
            full = [o for o in _enumerate({c: legal[c] for c in [*chosen, cid]}) if len(o) == len(chosen) + 1]
            real = [sum(o[c] != chosen[c] for c in chosen) for o in full
                    if any(o[cid] == iid and all(o[c] == i for c, i in held.items() if c != own)
                           for own, iid in held.items())]
            if swap is None:
                missing += 1
                assert not real, (kind, seed)
                continue
            offered += 1
            applied = {**chosen, **swap["moves"], cid: swap["instructor_id"]}
            assert applied in full and len(swap["moves"]) == min(real), (kind, seed)
            assert chosen[swap["class_id"]] == swap["instructor_id"] and applied[swap["class_id"]] == swap["replacement_id"]
    assert offered and (missing or kind != "unlike_history")
