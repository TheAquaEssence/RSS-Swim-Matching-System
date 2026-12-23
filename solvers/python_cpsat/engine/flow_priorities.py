"""Fixed-slot priorities solved as an exact sequence of minimum-cost flows.

Every stage applies the same rules as the CP-SAT baseline in
``fixed_class_workflow`` and ``slot_quality``. Coverage, claims, the shortage
draw and compatibility are linear, so each narrows the slot to its optimal
assignments. The two-point average limit couples the whole slot and is kept as
an explicit bound on every later stage.
"""

from bisect import bisect_right
from time import monotonic

import numpy as np

from .claim_plan import (
    claim_tiers, conflicting_groups, draw_order, rank_component, record_displaced, record_shortage,
)
from .config import CPSAT
from .slot_flow import FlowSolver, Slot, value
from .slot_quality import (
    AVERAGE_LIMIT, SCALE, QualityOutcome, comparable_scores, familiar_options, kept_scores,
    record_quality,
)

DRAW_BATCH = 16  # Powers of two per flow, well inside the cost range.


class FlowPriorities:
    def __init__(self, scores, sizes, plan, seconds):
        deadline = monotonic() + seconds

        def check():
            if monotonic() > deadline:
                raise RuntimeError("Could not prove the fixed-slot optimum within the time limit")

        self.flow = FlowSolver(check)
        self.scores, self.sizes, self.plan = scores, sizes, plan
        self.bookings = sorted(sizes)
        self.staff = sorted({iid for _, iid in scores})
        self.row = {cid: n for n, cid in enumerate(self.bookings)}
        self.column = {iid: n for n, iid in enumerate(self.staff)}
        self.shape = len(self.bookings), len(self.staff)

    def solve(self, terms, kept):
        slot = Slot.of(self._weights(dict.fromkeys(self.scores, 1)).astype(bool))
        covered = self._best(slot, self._weights({e: self.sizes[e[0]] for e in self.scores}))
        self._compare_indirect_claims(covered)
        slot = self._best_claims(covered, self.plan.ranks)
        slot = self._select_bookings(slot, terms)
        chosen = self._optimize_quality(slot, kept)
        record_displaced(self.plan, chosen, lambda edge: self._feasible(
            covered.force(self.row[edge[0]], self.column[edge[1]])))
        return chosen

    def _weights(self, values):
        weights = np.zeros(self.shape, dtype=np.int64)
        for (cid, iid), number in values.items():
            weights[self.row[cid], self.column[iid]] = number
        return weights

    def _match(self, slot, weights):
        match = self.flow.solve(slot, weights)
        if match is None:
            raise RuntimeError("Could not prove a fixed-slot priority")
        return match

    def _best(self, slot, weights):
        return self.flow.optimal(slot, weights, self._match(slot, weights))

    def _feasible(self, slot):
        return self.flow.solve(slot, np.zeros(self.shape, dtype=np.int64)) is not None

    def _assignment(self, match):
        return {cid: self.staff[i] for cid, i in zip(self.bookings, match) if i >= 0}

    def _best_claims(self, slot, edges):
        # Settle each optimal histogram bin before comparing the next weaker rank.
        for tier in claim_tiers(self.plan, edges):
            slot = self._best(slot, self._weights(dict.fromkeys(tier, 1)))
        return slot

    def _compare_indirect_claims(self, covered):
        """At fixed coverage, test whether each group's best claims can coexist.

        Only groups in conflict need a common lesson measure. Each group's best
        outcomes describe a face of the same flow, so their intersection is a
        flow as well.
        """
        plan = self.plan
        goals = {}
        while len(set(plan.measures.values())) > 1:
            groups = dict(enumerate(sorted(plan.components, key=min)))
            for component in groups.values():
                key = frozenset(component)
                if key not in goals:
                    goals[key] = self._best_claims(covered, component)

            def feasible(indices):
                slot = covered
                for i in indices:
                    slot = slot.intersect(goals[frozenset(groups[i])])
                return self._feasible(slot)

            conflicts = conflicting_groups(groups, feasible)
            if not conflicts:
                return
            for conflict in conflicts:
                merged = set().union(*(groups[i] for i in conflict))
                plan.components = [g for g in plan.components if g.isdisjoint(merged)]
                rank_component(plan, merged)

    def _select_bookings(self, slot, terms):
        """Settle which bookings are staffed. Return a slot requiring exactly those."""
        match = self._match(slot, np.zeros(self.shape, dtype=np.int64))
        tied = [self.bookings[n] for n in np.flatnonzero(self.flow.varying(slot, match))]
        if tied:
            term, order = draw_order(tied, terms)
            # Exact lexicographic inclusion, a batch of bookings at a time.
            for start in range(0, len(order), DRAW_BATCH):
                rows = np.array([self.row[c] for c in order[start:start + DRAW_BATCH]])
                weights = np.zeros(self.shape, dtype=np.int64)
                weights[rows] = (1 << np.arange(len(rows))[::-1])[:, None]
                match = self._match(slot, weights)
                included = np.zeros(self.shape[0], bool)
                included[rows] = match[rows] >= 0
                dropped = np.zeros(self.shape[0], bool)
                dropped[rows] = match[rows] < 0
                slot = slot.select(included, dropped)
            record_shortage(self.plan, term, order, set(self._assignment(match)))
        staffed = match >= 0
        return slot.select(staffed, ~staffed)

    def _optimize_quality(self, slot, kept):
        scores, plan, flow = self.scores, self.plan, self.flow
        fixed, _ = kept_scores(kept)
        compared, assessed = comparable_scores(scores)
        staffed = {self.bookings[n] for n in np.flatnonzero(slot.required)}
        active = [e for e in compared if e[0] in staffed]
        if not active:
            # No numerical decision. Canonical order resolves ties.
            return set(self._assignment(self._match(slot, np.zeros(self.shape, dtype=np.int64))).items())
        count = len(fixed) + sum(n for cid, n in assessed.items() if cid in staffed)
        total = self._weights({e: compared[e][0] * assessed[e[0]] for e in active})
        cap = min(fixed, default=100 * SCALE)
        # Unassessed bookings never restrict the weakest score.
        weakest = np.full(self.shape, 100 * SCALE, dtype=np.int64)
        for edge in active:
            weakest[self.row[edge[0]], self.column[edge[1]]] = compared[edge][1]

        def lowest(match):
            rows = np.flatnonzero(match >= 0)
            return min(cap, int(weakest[rows, match[rows]].min()))

        original = self._match(slot, total)
        maximum = value(original, total)
        # The kept total is the same everywhere, so it cancels out of the limit.
        bound = maximum - AVERAGE_LIMIT * SCALE * count
        original_minimum = lowest(original)

        # The highest floor that still leaves an assignment within the limit.
        floors = sorted({min(cap, int(v)) for v in weakest[slot.allowed]})
        reached = bisect_right(floors, original_minimum) - 1
        unreachable = len(floors)
        balanced = original
        while unreachable - reached > 1:
            middle = (reached + unreachable) // 2
            match = flow.solve(slot.only(weakest >= floors[middle]), total)
            if match is None or value(match, total) < bound:
                unreachable = middle
            else:
                reached, balanced = middle, match
        minimum = floors[reached]
        slot = slot.only(weakest >= minimum)

        # Probe the full feasible set after fairness, without fixing the balanced
        # example or allowing a preference on one booking to shift another's limit.
        eligible = {}
        current = self._assignment(balanced)
        for cid in sorted({e[0] for e in active
                           if e in plan.familiar and e not in plan.ranks and scores[e][1]}):
            totals, possible = flow.forced(slot, total, balanced, self.row[cid])
            within = {self.staff[i] for i in np.flatnonzero(possible & (totals >= bound))}
            # Only measured scores can support a compatibility gap.
            choices = [e for e in active if e[0] == cid and scores[e][1]]
            if not any(e[1] in within for e in choices):
                continue
            top = max(scores[e][0] for e in choices if e[1] in within)
            # Prefer the previous assignment as the comparator when it ties for best.
            alternative = current[cid] if scores[cid, current[cid]][0] == top else min(
                e[1] for e in choices if e[1] in within and scores[e][0] == top)
            eligible.update(familiar_options(choices, scores, plan, top, alternative))
        chosen = balanced
        if eligible:
            preferred = self._weights(dict.fromkeys(eligible, 1)).astype(bool)
            chosen = flow.best_with_most(slot, total, preferred, bound, balanced)
        assignment = self._assignment(chosen)
        record_quality(plan, scores, kept, eligible, QualityOutcome(
            self._assignment(original), current, assignment, minimum > original_minimum))
        return set(assignment.items())


def solve_flow_priorities(scores, sizes, plan, terms, kept, seconds):
    """Return the chosen (booking, instructor) edges and record the reasons."""
    if not scores:
        record_displaced(plan, set(), lambda edge: False)
        return set()
    engine = FlowPriorities(scores, sizes, plan, seconds)
    chosen = engine.solve(terms, kept)
    if CPSAT["log_search_progress"]:
        print(f"Minimum-cost flow proved every priority in {engine.flow.solves} solves")
    return chosen
