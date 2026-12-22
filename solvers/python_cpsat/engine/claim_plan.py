"""Continuity claims and shortage records shared by both fixed-slot optimizers."""

from collections import defaultdict
from dataclasses import dataclass, field
from hashlib import sha256


@dataclass
class ContinuityPlan:
    # One edge per booking and instructor, regardless of returning member count.
    ranks: dict = field(default_factory=dict)
    counts: dict = field(default_factory=dict)
    private: set = field(default_factory=set)
    components: list = field(default_factory=list)
    members: dict = field(default_factory=dict)
    measures: dict = field(default_factory=dict)
    disputed: set = field(default_factory=set)
    flags: dict = field(default_factory=dict)
    familiar: set = field(default_factory=set)
    quality: dict = field(default_factory=dict)
    reasons: dict = field(default_factory=dict)
    shortage: dict = field(default_factory=dict)
    displaced: dict = field(default_factory=dict)

    def flag(self, sid, code):
        codes = self.flags.setdefault(sid, [])
        if code not in codes:
            codes.append(code)


def rank_component(plan, component):
    ids = [sid for edge in component for sid in plan.members[edge]]
    measure = next((unit for unit in ("actual", "scheduled", "reported")
                    if all(unit in plan.counts[sid] for sid in ids)), None)
    if not measure:
        for sid in ids:
            plan.flag(sid, "insufficient_teaching_history")
        for edge in component:
            plan.ranks.pop(edge, None)
            plan.measures.pop(edge, None)
        return
    for edge in component:
        strength = max(plan.counts[sid][measure] for sid in plan.members[edge])
        plan.ranks[edge] = strength, edge[0] in plan.private
        plan.measures[edge] = measure
    plan.components.append(component)


def claim_tiers(plan, edges):
    """Group claims of equal rank, strongest first."""
    tiers = defaultdict(list)
    for edge in sorted(edges):
        tiers[plan.ranks[edge]].append(edge)
    return [tiers[rank] for rank in sorted(tiers, reverse=True)]


def conflicting_groups(groups, feasible, core_of=set):
    """Connect overlapping conflicts before discarding any incomparable claims.

    ``feasible`` tests whether groups can coexist. ``core_of`` may narrow a set
    that was just found infeasible.
    """
    pending = [frozenset(groups)]
    visited = set()
    conflicts = []
    while pending:
        candidates = pending.pop()
        if candidates in visited or any(candidates <= group for group in conflicts):
            continue
        visited.add(candidates)
        if feasible(candidates):
            continue
        core = set(core_of(candidates))
        # A sufficient set may include unrelated claims. Remove those first.
        for i in sorted(core):
            if len(core) > 1 and not feasible(core - {i}):
                core.remove(i)
        if not core:
            raise RuntimeError("Could not identify competing continuity claims")
        # Any other minimal conflict must omit at least one member of this one.
        pending.extend(candidates - {i} for i in sorted(core))
        for prior in conflicts.copy():
            if not prior.isdisjoint(core):
                conflicts.remove(prior)
                core.update(prior)
        conflicts.append(core)
    return conflicts


def draw_order(tied, terms):
    """Return the common term, if any, and the reproducible inclusion order."""
    term = next(iter(terms)) if len(terms) == 1 else ""
    # An empty term keeps the same reproducible draw without favoring low IDs.
    return term, sorted(tied, key=lambda cid: (sha256(f"{term}\0{cid}".encode()).digest(), cid))


def record_shortage(plan, term, order, selected):
    basis = (f"Registration term {term} and stable booking IDs" if term else
             "Missing or conflicting registration term. A reproducible draw using stable booking IDs")
    tied = set(order)
    plan.shortage = dict(term=term or None, affected=order, selected=sorted(tied & selected),
                         open=sorted(tied - selected),
                         message=f"Insufficient capacity. {basis} determined the provisional selection "
                                 "among equal-priority bookings. Review alternatives.")


def record_displaced(plan, chosen, possible):
    """Explain lost claims. ``possible`` tests an edge at maximum coverage alone."""
    for edge in sorted(plan.ranks.keys() - chosen):
        # A lost edge is coverage-critical only if forcing it is infeasible
        # before any continuity or score objectives have been fixed.
        outcome = possible(edge)
        if outcome is None:
            code = "continuity_displaced"
        elif outcome:
            code = "continuity_capacity_conflict"
            plan.disputed.update(plan.members[edge])
        else:
            code = "continuity_displaced_for_coverage"
        for sid in plan.members[edge]:
            plan.flag(sid, code)
            plan.displaced[sid] = dict(instructor_id=edge[1], reason=code)
