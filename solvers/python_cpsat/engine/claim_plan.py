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
    # Past instructors who are not protected, compared only at full coverage.
    backups: dict = field(default_factory=dict)
    backup_members: dict = field(default_factory=dict)
    backup_units: dict = field(default_factory=dict)
    # One entry per open booking that a protected instructor could teach.
    swaps: dict = field(default_factory=dict)

    def flag(self, sid, code):
        codes = self.flags.setdefault(sid, [])
        if code not in codes:
            codes.append(code)

    def only_familiar(self, edge):
        """A claim or a counted backup already has a higher priority."""
        return edge in self.familiar and edge not in self.ranks and edge not in self.backups

    def add_backups(self, cid, options):
        """Rank one booking's backups from ``(iid, sid, unit, lessons, last)`` rows.

        The strongest member speaks for a pair. Equal counts prefer the more recent.
        """
        best = {}
        for iid, sid, unit, lessons, last in options:
            self.backup_members.setdefault((cid, iid), []).append(sid)
            best[iid] = max(best.get(iid, (0, "", "")), (lessons, last, unit))
        for iid, (lessons, last, unit) in best.items():
            newer = {other[1] for other in best.values() if other[0] == lessons and other[1] > last}
            self.backups[cid, iid] = lessons, cid in self.private, -len(newer)
            self.backup_units[cid, iid] = unit


def best_count(counts):
    """Return the most reliable unit of one relationship and its lessons."""
    return next((unit, counts[unit]) for unit in ("actual", "reported", "scheduled", "estimated") if unit in counts)


def rank_component(plan, component):
    ids = [sid for edge in component for sid in plan.members[edge]]
    measure = next((unit for unit in ("actual", "scheduled", "reported")
                    if all(unit in plan.counts[sid] for sid in ids)), None)
    # A confirmed count stands in for an estimate, so the two can be compared.
    if not measure and any("estimated" in plan.counts[sid] for sid in ids):
        measure = "estimated"
    if not measure:
        for sid in ids:
            plan.flag(sid, "insufficient_teaching_history")
        for edge in component:
            plan.ranks.pop(edge, None)
            plan.measures.pop(edge, None)
        return
    for edge in component:
        strength = max(plan.counts[sid].get(measure) or best_count(plan.counts[sid])[1] for sid in plan.members[edge])
        plan.ranks[edge] = strength, edge[0] in plan.private
        plan.measures[edge] = measure
    plan.components.append(component)


def claim_tiers(ranks):
    """Group claims of equal rank, strongest first."""
    tiers = defaultdict(list)
    for edge in sorted(ranks):
        tiers[ranks[edge]].append(edge)
    return [tiers[rank] for rank in sorted(tiers, reverse=True)]


def draw_order(tied, terms):
    """Return the common term, if any, and the reproducible inclusion order."""
    term = next(iter(terms)) if len(terms) == 1 else ""
    # An empty term keeps the same reproducible draw without favoring low IDs.
    return term, sorted(tied, key=lambda cid: (sha256(f"{term}\0{cid}".encode()).digest(), cid))


def record_shortage(plan, term, order, selected):
    basis = (f"A repeatable draw using registration term {term} and booking IDs" if term else
             "The registration term is missing or conflicting, so a repeatable draw using booking IDs")
    tied = set(order)
    plan.shortage = dict(term=term or None, affected=order, selected=sorted(tied & selected),
                         open=sorted(tied - selected),
                         message="Not enough eligible instructors for every booking. "
                                 f"{basis} chose between bookings of equal priority. Review alternatives.")


def record_displaced(plan, chosen, before, covered):
    """Explain lost claims.

    A protected claim only ever loses to another protected claim. ``before`` and
    ``covered`` test one backup with those claims fixed, without and with full coverage.
    """
    for edge in sorted(plan.ranks.keys() - chosen):
        for sid in plan.members[edge]:
            plan.disputed.add(sid)
            plan.flag(sid, "continuity_capacity_conflict")
            plan.displaced[sid] = dict(instructor_id=edge[1], reason="continuity_capacity_conflict")
    assigned = dict(chosen)
    strongest = {}
    for edge in sorted(plan.backups, key=lambda e: (plan.backups[e], e)):
        strongest[edge[0]] = edge
    for cid, edge in sorted(strongest.items()):
        taken = cid, assigned.get(cid)
        if taken in plan.ranks or plan.backups.get(taken) == plan.backups[edge]:
            continue
        if before(edge) and covered(edge) is False:
            for sid in plan.backup_members[edge]:
                plan.flag(sid, "continuity_displaced_for_coverage")
                plan.displaced.setdefault(sid, dict(instructor_id=edge[1], reason="continuity_displaced_for_coverage"))
