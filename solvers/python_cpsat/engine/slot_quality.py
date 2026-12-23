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
    """The assignment after each stage and whether fairness raised the lowest score."""

    original: dict
    balanced: dict
    chosen: dict
    fairer: bool


def comparable_scores(scores):
    """Return comparison values by edge and assessed members by booking.

    An instructor with an incomplete personality profile has no score. For the
    comparison only, their edge takes the booking's average over its scored
    instructors, so missing traits neither help nor harm them. The stand-in is
    never reported. Bookings without any score stay outside the comparison.
    """
    measured = {}
    for (cid, _), (score, members) in scores.items():
        if members:
            measured.setdefault(cid, []).append((score, min(members), len(members)))

    def average(values):
        return (2 * sum(values) + len(values)) // (2 * len(values))

    standins = {cid: (average([r[0] for r in rows]), average([r[1] for r in rows]))
                for cid, rows in measured.items()}
    compared = {e: (score, min(members)) if members else standins[e[0]]
                for e, (score, members) in scores.items() if e[0] in standins}
    return compared, {cid: rows[0][2] for cid, rows in measured.items()}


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
    compared, weights = comparable_scores(scores)
    active = {e: var for e, var in variables.items() if e[0] in selected and e in compared}
    count = len(fixed) + sum(n for cid, n in weights.items() if cid in selected)
    total = constant + sum(
        var * (compared[e][0] * weights[e[0]]) for e, var in active.items()
    )

    if not active:
        # No numerical decision. Canonical model order and single-worker search resolve ties.
        best(0)
        return set(assignment().items())

    maximum = best(total)
    original = assignment()
    original_min = min(
        fixed + [compared[e][1] for e in original.items() if e in active]
    )
    model.Add(total >= maximum - AVERAGE_LIMIT * SCALE * count)
    weakest = model.NewIntVar(0, min(fixed, default=100 * SCALE), "weakest_assessed")
    for edge, var in active.items():
        model.Add(weakest <= compared[edge][1]).OnlyEnforceIf(var)
    minimum = best(weakest, freeze=True)
    if minimum > original_min:
        best(total)
        balanced = assignment()
    else:
        balanced = original

    # Probe the full feasible set after fairness, without fixing the balanced
    # example or allowing a preference on one booking to shift another's limit.
    eligible = {}
    for cid in sorted(
        {e[0] for e in active if e in plan.familiar and e not in plan.ranks and scores[e][1]}
    ):
        # Only measured scores can support a compatibility gap.
        choices = [e for e in active if e[0] == cid and scores[e][1]]
        # Prefer the previous assignment as the comparator when it ties for best.
        previous = cid, balanced[cid]
        top = best(sum(active[e] * (scores[e][0] + 1) for e in choices)) - 1
        if top < 0:
            continue
        alternative = balanced[cid] if scores[previous][0] == top else assignment()[cid]
        eligible.update(familiar_options(choices, scores, plan, top, alternative))
    chosen = balanced
    if eligible:
        preferred = best(sum(active[e] for e in eligible), freeze=True)
        if preferred > sum(e in eligible for e in balanced.items()):
            # Fall back to maximum compatibility within the final tied set.
            best(total)
            chosen = assignment()
    record_quality(plan, scores, kept, eligible, QualityOutcome(
        original, balanced, chosen, minimum > original_min))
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


def _measured(assignment, scores, fixed, constant):
    """Average, lowest and count over real scores only."""
    members = [scores[e] for e in assignment.items() if scores[e][1]]
    values = fixed + [v for _, known in members for v in known]
    total = constant + sum(score * len(known) for score, known in members)
    count = len(values)
    return (total / (count * SCALE), min(values) / SCALE, count) if count else (None, None, 0)


def record_quality(plan, scores, kept, eligible, outcome):
    fixed, constant = kept_scores(kept)
    original, balanced, chosen = outcome.original, outcome.balanced, outcome.chosen
    maximum, original_min, _ = _measured(original, scores, fixed, constant)
    fair, fair_min, _ = _measured(balanced, scores, fixed, constant)
    average, minimum, count = _measured(chosen, scores, fixed, constant)
    if not count:
        return
    plan.quality = dict(
        maximum_average=maximum,
        original_minimum=original_min,
        minimum=minimum,
        average=average,
        assessed_count=count,
        tolerance=AVERAGE_LIMIT,
    )
    # Explain fairness only when the measured scores show it.
    fairer = outcome.fairer and None not in (original_min, fair_min) and fair_min > original_min
    for cid, iid in chosen.items():
        reasons = []
        if fairer and balanced[cid] != original[cid]:
            reasons.append(
                dict(
                    code="fairness",
                    **plan.quality,
                    balanced_average=fair,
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
