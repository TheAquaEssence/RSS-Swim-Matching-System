"""Lower priorities on a fixed set of bookings, using integer score hundredths."""

from dataclasses import dataclass

from ortools.sat.python import cp_model

from .booking_scores import individual_scores
from .config import CPSAT

SCALE = CPSAT["score_scale_factor"]
AVERAGE_LIMIT = 2
FAMILIAR_LIMIT = 5


@dataclass
class QualityOutcome:
    """Totals in weighted hundredths, with the assignment after each stage."""

    count: int
    maximum: int
    original_minimum: int
    minimum: int
    fair_total: int
    final_total: int
    original: dict
    balanced: dict
    chosen: dict


def kept_scores(kept):
    """Individual scores and weighted total of assessed Keep assignments."""
    fixed = [
        round(v * SCALE) for m in kept for v in individual_scores(m) if v is not None
    ]
    constant = sum(
        round(m["compatibility_score"] * SCALE)
        * sum(v is not None for v in individual_scores(m))
        for m in kept
        if m["compatibility_score"] is not None
    )
    return fixed, constant


def optimize_quality(slot, solver, solve, selected, plan, kept):
    model, variables, scores = slot.model, slot.variables, slot.scores

    def best(expression, *, freeze=False):
        model.Maximize(expression)
        if solve(model) != cp_model.OPTIMAL:
            raise RuntimeError("Could not prove fixed-slot quality priority")
        optimum = solver.Value(expression)
        if freeze:
            model.Add(expression == optimum)
        return optimum

    def assignment():
        return {cid: iid for (cid, iid), var in variables.items() if solver.Value(var)}

    fixed, constant = kept_scores(kept)
    active = {
        e: var for e, var in variables.items() if e[0] in selected and scores[e][1]
    }
    weights = {e[0]: len(scores[e][1]) for e in active}
    count = len(fixed) + sum(weights.values())
    total = constant + sum(
        var * (scores[e][0] * weights[e[0]]) for e, var in active.items()
    )

    if not active:
        # No numerical decision. Canonical model order and single-worker search resolve ties.
        best(0)
        return set(assignment().items())

    maximum = best(total)
    original = assignment()
    original_min = min(
        fixed + [min(scores[e][1]) for e in original.items() if e in active]
    )
    model.Add(total >= maximum - AVERAGE_LIMIT * SCALE * count)
    weakest = model.NewIntVar(0, min(fixed, default=100 * SCALE), "weakest_assessed")
    for edge, var in active.items():
        model.Add(weakest <= min(scores[edge][1])).OnlyEnforceIf(var)
    minimum = best(weakest, freeze=True)
    if minimum > original_min:
        fair_total = best(total)
        balanced = assignment()
    else:
        fair_total, balanced = maximum, original

    # Probe the full feasible set after fairness, without fixing the balanced
    # example or allowing a preference on one booking to shift another's limit.
    eligible = {}
    for cid in sorted(
        {e[0] for e in active if e in plan.familiar and e not in plan.ranks}
    ):
        choices = [e for e in active if e[0] == cid]
        # Prefer the previous assignment as the comparator when it ties for best.
        previous = cid, balanced[cid]
        top = best(sum(active[e] * scores[e][0] for e in choices))
        alternative = balanced[cid] if scores[previous][0] == top else assignment()[cid]
        eligible.update(familiar_options(choices, scores, plan, top, alternative))
    final_total, chosen = fair_total, balanced
    if eligible:
        preferred = best(sum(active[e] for e in eligible), freeze=True)
        if preferred > sum(e in eligible for e in balanced.items()):
            # Fall back to maximum compatibility within the final tied set.
            final_total = best(total)
            chosen = assignment()
    record_quality(plan, scores, eligible, QualityOutcome(
        count, maximum, original_min, minimum, fair_total, final_total,
        original, balanced, chosen,
    ))
    return set(chosen.items())


def familiar_options(choices, scores, plan, top, alternative):
    """Familiar edges of one booking within the limit of its best feasible score."""
    eligible = {}
    for e in choices:
        gap = top - scores[e][0]
        if (
            e in plan.familiar
            and e not in plan.ranks
            and 0 <= gap <= FAMILIAR_LIMIT * SCALE
        ):
            eligible[e] = dict(
                instructor_id=e[1],
                score=scores[e][0] / SCALE,
                alternative_instructor_id=alternative,
                alternative_score=top / SCALE,
                gap=gap / SCALE,
                threshold=FAMILIAR_LIMIT,
            )
    return eligible


def record_quality(plan, scores, eligible, outcome):
    count, original_min, minimum = outcome.count, outcome.original_minimum, outcome.minimum
    original, balanced = outcome.original, outcome.balanced
    fair_total, chosen = outcome.fair_total, outcome.chosen
    plan.quality = dict(
        maximum_average=outcome.maximum / (count * SCALE),
        original_minimum=original_min / SCALE,
        minimum=minimum / SCALE,
        average=outcome.final_total / (count * SCALE),
        assessed_count=count,
        tolerance=AVERAGE_LIMIT,
    )
    for cid, iid in chosen.items():
        reasons = []
        if minimum > original_min and balanced[cid] != original[cid]:
            reasons.append(
                dict(
                    code="fairness",
                    **plan.quality,
                    balanced_average=fair_total / (count * SCALE),
                    alternative_instructor_id=original[cid],
                    alternative_score=_points(scores[cid, original[cid]][0]),
                )
            )
        if eligible and balanced[cid] != iid:
            if (cid, iid) in eligible and (cid, balanced[cid]) not in eligible:
                reason = dict(code="familiarity", **eligible[cid, iid])
                if reason["alternative_instructor_id"] == iid:
                    # The familiar choice is itself the highest scoring edge.
                    # Show the displaced instructor, keeping the gap to the best at zero.
                    reason.update(
                        alternative_instructor_id=balanced[cid],
                        alternative_score=_points(scores[cid, balanced[cid]][0]),
                        best_score=reason["score"],
                    )
                reasons.append(reason)
            else:
                reasons.append(
                    dict(
                        code="familiarity_reassignment",
                        alternative_instructor_id=balanced[cid],
                        alternative_score=_points(scores[cid, balanced[cid]][0]),
                    )
                )
        if reasons:
            plan.reasons[cid] = reasons


def _points(value):
    return None if value is None else value / SCALE
