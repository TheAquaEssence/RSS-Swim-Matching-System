from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from hashlib import sha256
from time import monotonic
from typing import Dict, List, Set, Tuple

from ortools.sat.python import cp_model

from core.entity_ids import EntityId
from core.scoring import CompatibilityScorer

from .config import CPSAT
from .data_loader import Class, DataLoader, HistoricalPairing, Instructor, Swimmer
from .hard_constraints import (
    individual_candidate_is_feasible as _individual_candidate_is_feasible,
    pair_candidate_is_feasible as _pair_candidate_is_feasible,
    pair_satisfies_constraints,
    swimmer_excludes_instructor as _notes_block_instructor,
)
from .booking_scores import score_members
from .slot_quality import optimize_quality
from .phase1_continuity import _continuity_hc_check
from .phase2_cpsat import _resolve_min_auto_assign_score, _resolve_time_limit_seconds


IndividualClass = Tuple[Class, Swimmer]
PairClass = Tuple[Class, Swimmer, Swimmer]
ClassInstructorKey = Tuple[EntityId, EntityId]


def preassigned_pass_fixed_rosters(
    individual_classes: List[IndividualClass],
    pair_classes: List[PairClass],
    instructors: List[Instructor],
) -> Tuple[List[Dict], List[IndividualClass], List[PairClass], List[Instructor]]:
    instructor_lookup = {instructor.instructor_id: instructor for instructor in instructors}
    reserved_instructor_ids: Set[EntityId] = set()
    preassigned_matches: List[Dict] = []
    unmatched_individual_classes: List[IndividualClass] = []
    unmatched_pair_classes: List[PairClass] = []

    for class_obj, swimmer in individual_classes:
        instructor_id = class_obj.instructor_id
        if instructor_id is None or instructor_id not in instructor_lookup or instructor_id in reserved_instructor_ids:
            unmatched_individual_classes.append((class_obj, swimmer))
            continue
        instructor = instructor_lookup[instructor_id]
        if not _individual_candidate_is_feasible(swimmer, instructor):
            unmatched_individual_classes.append((class_obj, swimmer))
            continue
        reserved_instructor_ids.add(instructor_id)
        preassigned_matches.append({
            "class_id": class_obj.class_id,
            "type": "individual",
            "swimmer_id": swimmer.swimmer_id,
            "swimmer": swimmer,
            "instructor_id": instructor_id,
            "match_type": "pre-assigned",
            "flag_codes": ["pre_assigned_instructor"],
        })

    for class_obj, swimmer1, swimmer2 in pair_classes:
        instructor_id = class_obj.instructor_id
        if instructor_id is None or instructor_id not in instructor_lookup or instructor_id in reserved_instructor_ids:
            unmatched_pair_classes.append((class_obj, swimmer1, swimmer2))
            continue
        instructor = instructor_lookup[instructor_id]
        if not _pair_candidate_is_feasible(swimmer1, swimmer2, instructor):
            unmatched_pair_classes.append((class_obj, swimmer1, swimmer2))
            continue
        reserved_instructor_ids.add(instructor_id)
        preassigned_matches.append({
            "class_id": class_obj.class_id,
            "type": "pair",
            "swimmer_1_id": swimmer1.swimmer_id,
            "swimmer_2_id": swimmer2.swimmer_id,
            "swimmer_1": swimmer1,
            "swimmer_2": swimmer2,
            "instructor_id": instructor_id,
            "match_type": "pre-assigned",
            "flag_codes": ["pre_assigned_instructor"],
        })

    available_instructors = [
        instructor for instructor in instructors
        if instructor.instructor_id not in reserved_instructor_ids
    ]
    return (
        preassigned_matches,
        unmatched_individual_classes,
        unmatched_pair_classes,
        available_instructors,
    )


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


def continuity_pass_fixed_rosters(
    individual_classes: List[IndividualClass],
    pair_classes: List[PairClass],
    instructors: List[Instructor],
    historical_pairings: List[HistoricalPairing],
    *, evidence=None, locked=(),
) -> ContinuityPlan:
    """Collect eligible claims without reserving any instructor."""
    plan = ContinuityPlan()
    history = {h.swimmer_id: h for h in historical_pairings}
    pool = {i.instructor_id: i for i in instructors}
    counts, private = plan.counts, plan.private
    for booking, *members in [*individual_classes, *pair_classes]:
        cid = booking.class_id
        if len(members) == 1 and getattr(booking, "booking_type", "") == "private":
            private.add(cid)
        for member in members:
            sid = member.swimmer_id
            record = history.get(sid)
            info = (evidence or {}).get(sid, {})
            plan.familiar.update((cid, iid) for iid in info.get("familiar", ()))
            if not record:
                if info.get("instructor_id"):
                    plan.flag(sid, "continuity_unavailable")
                continue
            iid = record.instructor_id
            if iid not in pool:
                plan.flag(sid, "continuity_locked" if iid in locked else "continuity_unavailable")
                continue
            instructor = pool[iid]
            if any(_notes_block_instructor(s, instructor) for s in members):
                plan.flag(sid, "continuity_excluded")
                continue
            blocked = False
            for partner in members:
                allowed, flags = _continuity_hc_check(partner, instructor)
                if not allowed:
                    blocked = True
                    for code in flags:
                        plan.flag(partner.swimmer_id, code)
            if blocked or (len(members) == 2 and not pair_satisfies_constraints(*members)):
                continue
            edge = cid, iid
            counts[sid] = info.get("counts", {"reported": record.num_sessions})
            plan.members.setdefault(edge, []).append(sid)

    # Claims sharing a booking or instructor must use the same evidence unit.
    connected = defaultdict(set)
    for edge in plan.members:
        cid, iid = edge
        connected["class", cid].add(edge)
        connected["staff", iid].add(edge)
    pending = set(plan.members)
    while pending:
        component = set()
        frontier = [pending.pop()]
        while frontier:
            edge = frontier.pop()
            component.add(edge)
            cid, iid = edge
            adjacent = (connected["class", cid] | connected["staff", iid]) & pending
            pending.difference_update(adjacent)
            frontier.extend(adjacent)
        _rank_component(plan, component)
    return plan


def _rank_component(plan, component):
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


@dataclass
class FixedSlot:
    model: cp_model.CpModel
    variables: dict[ClassInstructorKey, cp_model.IntVar]
    coverage: cp_model.LinearExpr | int
    scores: dict[ClassInstructorKey, tuple[int | None, list[int]]]
    assigned: dict[EntityId, cp_model.IntVar]
    equivalents: dict[tuple, set[EntityId]]


def _select_bookings(slot, solver, solve, fix_best, plan, terms):
    """Find exactly the bookings whose membership varies at the frozen priorities."""
    assigned = slot.assigned
    initial = {cid for cid, var in assigned.items() if solver.Value(var)}
    if len(initial) == len(assigned):
        return initial
    # With equal size, eligible staff and claim ranks, swapping an assigned
    # booking with an open one preserves every higher priority.
    remaining = set(assigned)
    for group in slot.equivalents.values():
        if group & initial and group - initial:
            remaining -= group
    while remaining:
        # Probe for changes in batches. A zero optimum proves the rest are forced.
        probe = slot.model.clone()
        probe.Maximize(sum(1 - assigned[c] if c in initial else assigned[c] for c in sorted(remaining)))
        if solve(probe) != cp_model.OPTIMAL:
            raise RuntimeError("Could not verify tied shortage bookings")
        changed = {c for c in remaining if bool(solver.Value(assigned[c])) != (c in initial)}
        if not changed:
            break
        for group in slot.equivalents.values():
            if group & changed:
                remaining -= group
    tied = set(assigned) - remaining
    if not tied:
        return initial
    term = next(iter(terms)) if len(terms) == 1 else ""
    # An empty term keeps the same reproducible draw without favoring low IDs.
    order = sorted(tied, key=lambda cid: (sha256(f"{term}\0{cid}".encode()).digest(), cid))
    # Exact lexicographic inclusion, keeping each objective inside int64.
    for start in range(0, len(order), 40):
        chunk = order[start:start + 40]
        fix_best(sum(assigned[c] * (1 << i) for i, c in enumerate(reversed(chunk))))
    selected = {c for c, expr in assigned.items() if solver.Value(expr)}
    basis = (f"Registration term {term} and stable booking IDs" if term else
             "Missing or conflicting registration term. A reproducible draw using stable booking IDs")
    plan.shortage = dict(term=term or None, affected=order, selected=sorted(tied & selected),
                         open=sorted(tied - selected),
                         message=f"Insufficient capacity. {basis} determined the provisional selection "
                                 "among equal-priority bookings. Review alternatives.")
    return selected


def _claim_tiers(slot, plan, edges):
    tiers = defaultdict(list)
    for edge in sorted(edges):
        tiers[plan.ranks[edge]].append(slot.variables[edge])
    return [sum(tiers[rank]) for rank in sorted(tiers, reverse=True)]


def _conflicting_groups(probe, solver, solve, groups):
    """Connect overlapping conflicts before discarding any incomparable claims."""
    def feasible(indices):
        probe.clear_assumptions()
        probe.add_assumptions([probe.get_bool_var_from_proto_index(i) for i in sorted(indices)])
        status = solve(probe)
        if status == cp_model.INFEASIBLE:
            return False
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            raise RuntimeError("Could not verify simultaneous continuity claims")
        return True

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
        core = set(solver.sufficient_assumptions_for_infeasibility())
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


def _compare_indirect_claims(slot, solver, solve, plan):
    """At fixed coverage, test whether each group's best claims can coexist.

    An adapted booking, for example, can require one of two different regular
    instructors. Only groups in conflict need a common lesson measure.
    """
    goals = {}
    while len(set(plan.measures.values())) > 1:
        probe = slot.model.clone()
        probe.clear_objective()
        groups = {}
        for component in sorted(plan.components, key=min):
            key = frozenset(component)
            # Try all single claims together. A singleton conflict proves
            # that coverage alone forces the loss of that claim.
            if key not in goals and len(component) == 1:
                goals[key] = [(slot.variables[min(component)], 1)]
            if key not in goals:
                local = slot.model.clone()
                goals[key] = []
                for tier in _claim_tiers(slot, plan, component):
                    local.Maximize(tier)
                    if solve(local) != cp_model.OPTIMAL:
                        raise RuntimeError("Could not verify competing continuity claims")
                    optimum = solver.Value(tier)
                    local.Add(tier == optimum)
                    goals[key].append((tier, optimum))
            if goals[key]:
                active = probe.NewBoolVar("preserve_claims")
                groups[active.index] = component
                for tier, optimum in goals[key]:
                    probe.Add(tier == optimum).OnlyEnforceIf(active)
        conflicts = _conflicting_groups(probe, solver, solve, groups)
        if not conflicts:
            return
        for conflict in conflicts:
            merged = set().union(*(groups[i] for i in conflict))
            if len(merged) == 1:
                goals[frozenset(merged)] = []
                continue
            plan.components = [group for group in plan.components if group.isdisjoint(merged)]
            _rank_component(plan, merged)
        # A changed rank can invalidate the shortage shortcut for identical bookings.
        slot.equivalents = {(cid,): {cid} for cid in slot.assigned}


def _solve_priorities(slot, solver, plan, terms, kept):
    """Fix each optimal histogram bin before comparing the next weaker rank."""
    model, variables = slot.model, slot.variables
    deadline = monotonic() + solver.parameters.max_time_in_seconds

    def solve(target):
        solver.parameters.max_time_in_seconds = max(0.001, deadline - monotonic())
        return solver.Solve(target)

    def fix_best(expression):
        model.Maximize(expression)
        if solve(model) != cp_model.OPTIMAL:
            raise RuntimeError("Could not prove fixed-roster coverage or continuity priority")
        model.Add(expression == solver.Value(expression))

    fix_best(slot.coverage)
    coverage_model = model.clone() if plan.ranks else None
    _compare_indirect_claims(slot, solver, solve, plan)
    for tier in _claim_tiers(slot, plan, plan.ranks):
        fix_best(tier)
    if coverage_model is not None and not plan.ranks:
        # A feasibility probe may have been the last solve.
        fix_best(slot.coverage)
    selected = _select_bookings(slot, solver, solve, fix_best, plan, terms)
    chosen = optimize_quality(slot, solver, solve, selected, plan, kept)
    for edge in plan.ranks.keys() - chosen:
        # A lost edge is coverage-critical only if forcing it is infeasible
        # before any continuity or score objectives have been fixed.
        coverage_model.clear_assumptions()
        coverage_model.add_assumption(variables[edge])
        status = solve(coverage_model)
        if status == cp_model.INFEASIBLE:
            code = "continuity_displaced_for_coverage"
        elif status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            code = "continuity_capacity_conflict"
            plan.disputed.update(plan.members[edge])
        else:
            code = "continuity_displaced"
        for sid in plan.members[edge]:
            plan.flag(sid, code)
            plan.displaced[sid] = dict(instructor_id=edge[1], reason=code)
    return chosen


def compatibility_pass_fixed_rosters(
    unmatched_individual_classes: List[IndividualClass],
    unmatched_pair_classes: List[PairClass],
    available_instructors: List[Instructor],
    scorer: CompatibilityScorer,
    data_loader: DataLoader,
    config: Dict | None = None,
    *, plan: ContinuityPlan | None = None, kept=(),
) -> List[Dict]:
    if (not unmatched_individual_classes and not unmatched_pair_classes) or not available_instructors:
        return []

    # Canonical variable order makes residual ties reproducible across restarts.
    unmatched_individual_classes = sorted(unmatched_individual_classes, key=lambda row: row[0].class_id)
    unmatched_pair_classes = sorted(unmatched_pair_classes, key=lambda row: row[0].class_id)
    available_instructors = sorted(available_instructors, key=lambda i: i.instructor_id)
    compatibility_scores, pair_details = _compute_class_scores(
        unmatched_individual_classes,
        unmatched_pair_classes,
        available_instructors,
        scorer,
        data_loader,
    )
    plan = plan or ContinuityPlan()
    slot = _build_fixed_class_model(
        unmatched_individual_classes,
        unmatched_pair_classes,
        available_instructors,
        compatibility_scores,
        pair_details, _resolve_min_auto_assign_score(config), plan.ranks,
    )

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = _resolve_time_limit_seconds(
        [entity[1] for entity in unmatched_individual_classes],
        [(entity[1], entity[2]) for entity in unmatched_pair_classes],
        available_instructors,
        config,
    )
    solver.parameters.num_workers = CPSAT['fixed_num_workers']
    solver.parameters.linearization_level = CPSAT['fixed_linearization_level']
    solver.parameters.log_search_progress = CPSAT["log_search_progress"]
    bookings = getattr(data_loader, "classes", {}).values() or [
        group[0] for group in [*unmatched_individual_classes, *unmatched_pair_classes]
    ]
    terms = {b.session for b in bookings if b.swimmer_1_id is not None}
    chosen = _solve_priorities(slot, solver, plan, terms, kept)

    matches: List[Dict] = []
    for class_obj, swimmer in unmatched_individual_classes:
        for instructor in available_instructors:
            if (class_obj.class_id, instructor.instructor_id) in chosen:
                matches.append({
                    "class_id": class_obj.class_id,
                    "type": "individual",
                    "swimmer_id": swimmer.swimmer_id,
                    "swimmer": swimmer,
                    "instructor_id": instructor.instructor_id,
                    "match_type": "compatibility",
                    "compatibility_score": compatibility_scores[("individual", class_obj.class_id, instructor.instructor_id)],
                })
                break

    for class_obj, swimmer1, swimmer2 in unmatched_pair_classes:
        for instructor in available_instructors:
            if (class_obj.class_id, instructor.instructor_id) in chosen:
                pair_score, swimmer_1_score, swimmer_2_score = pair_details[(class_obj.class_id, instructor.instructor_id)]
                matches.append({
                    "class_id": class_obj.class_id,
                    "type": "pair",
                    "swimmer_1_id": swimmer1.swimmer_id,
                    "swimmer_2_id": swimmer2.swimmer_id,
                    "swimmer_1": swimmer1,
                    "swimmer_2": swimmer2,
                    "instructor_id": instructor.instructor_id,
                    "match_type": "compatibility",
                    "compatibility_score": pair_score,
                    "swimmer_1_score": swimmer_1_score,
                    "swimmer_2_score": swimmer_2_score,
                })
                break
    for match in matches:
        edge = match["class_id"], match["instructor_id"]
        if edge[0] in plan.reasons:
            match["decision_reasons"] = plan.reasons[edge[0]]
        if edge[0] in plan.shortage.get("selected", ()):
            match["shortage"] = plan.shortage
        if edge in plan.ranks:
            match.update(match_type="continuity", num_sessions=plan.ranks[edge][0],
                         history_measure=plan.measures[edge], returning_swimmers=sorted(plan.members[edge]))
            if match["type"] == "pair" and len(plan.members[edge]) == 1:
                match["flag_codes"] = ["partial_continuity"]
    return matches


def _compute_class_scores(
    individual_classes: List[IndividualClass],
    pair_classes: List[PairClass],
    instructors: List[Instructor],
    scorer: CompatibilityScorer,
    data_loader: DataLoader,
):
    scores = {}
    pair_details = {}
    for booking, *members in [*individual_classes, *pair_classes]:
        for instructor in instructors:
            edge = booking.class_id, instructor.instructor_id
            score, values = score_members(members, instructor, scorer, data_loader)
            kind = "individual" if len(members) == 1 else "pair"
            scores[kind, *edge] = score
            if kind == "pair":
                pair_details[edge] = (score, *values)
    return scores, pair_details


def _build_fixed_class_model(
    individual_classes: List[IndividualClass],
    pair_classes: List[PairClass],
    instructors: List[Instructor],
    compatibility_scores,
    pair_details, min_auto_assign_score, claims,
):
    model = cp_model.CpModel()
    scale = CPSAT["score_scale_factor"]

    variables: Dict[ClassInstructorKey, cp_model.IntVar] = {}
    occupied = defaultdict(list)
    assigned = {}
    equivalents = defaultdict(set)
    scores = {}
    coverage = []
    for booking, *members in [*individual_classes, *pair_classes]:
        cid = booking.class_id
        kind = "individual" if len(members) == 1 else "pair"
        feasible = _individual_candidate_is_feasible if len(members) == 1 else _pair_candidate_is_feasible
        options = []
        signature = []
        for instructor in instructors:
            iid = instructor.instructor_id
            edge = cid, iid
            if not feasible(*members, instructor):
                continue
            score = compatibility_scores[kind, cid, iid]
            # Only internal callers can opt into a positive score floor.
            if score is not None and score < min_auto_assign_score and edge not in claims:
                continue
            var = model.NewBoolVar(f"class_{cid}_instr_{iid}")
            variables[edge] = var
            options.append(var)
            occupied[iid].append(var)
            signature.append((iid, claims.get(edge)))
            values = pair_details[edge][1:] if kind == "pair" else [score]
            known = [round(v * scale) for v in values if v is not None]
            scores[edge] = (round(score * scale) if known else None, known)
        if options:
            assigned[cid] = model.NewBoolVar(f"assigned_{cid}")
            model.Add(sum(options) == assigned[cid])
            coverage.append(len(members) * assigned[cid])
            equivalents[len(members), tuple(signature)].add(cid)
    for options in occupied.values():
        model.AddAtMostOne(options)
    return FixedSlot(model, variables, sum(coverage), scores, assigned, equivalents)


def validate_fixed_matches(matches: List[Dict], loader: DataLoader) -> None:
    """Check the combined proposal against bookings, even across solver phases."""
    occupied: Set[EntityId] = set()
    assigned: Dict[EntityId, EntityId] = {}
    for match in matches:
        booking = loader.classes.get(match.get("class_id"))
        if booking is None:
            raise RuntimeError("Fixed assignment missing its booking")
        iid = match["instructor_id"]
        if iid in occupied or booking.class_id in assigned:
            raise RuntimeError("Duplicate fixed assignment in the slot")
        occupied.add(iid)
        assigned[booking.class_id] = iid
        expected = [sid for sid in (booking.swimmer_1_id, booking.swimmer_2_id) if sid is not None]
        actual = ([match["swimmer_id"]] if match["type"] == "individual"
                  else [match["swimmer_1_id"], match["swimmer_2_id"]])
        if actual != expected:
            raise RuntimeError("Fixed assignment changed booked swimmers")
        if any(_notes_block_instructor(loader.swimmers[sid], loader.instructors[iid]) for sid in expected):
            raise RuntimeError("Fixed assignment violates a swimmer exclusion")
    for booking in loader.classes.values():
        if booking.instructor_id is not None and assigned.get(booking.class_id) != booking.instructor_id:
            raise RuntimeError("Fixed assignment changed a kept instructor")
