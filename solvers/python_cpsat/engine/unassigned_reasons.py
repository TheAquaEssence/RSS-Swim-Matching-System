"""Explain completed fixed-roster proposals using the pool from the same run."""

from .config import AGE_THRESHOLDS
from .fixed_class_workflow import _compute_class_scores, _notes_block_instructor
from .hard_constraints import instructor_qualification_violations
from .phase2_cpsat import _resolve_min_auto_assign_score


_MATCH_LABELS = {
    "pre-assigned": "kept",
    "continuity": "preserved for continuity",
    "compatibility": "newly matched",
}


def _qualification_gaps(swimmer, instructor):
    violations = instructor_qualification_violations(swimmer, instructor)
    if "HC-3" in violations:
        yield "baby" if swimmer.age < AGE_THRESHOLDS["baby_max"] else "adult"
    if "HC-2" in violations:
        yield "adapted"


def diagnose_fixed_booking(booking, members, instructors, assignments, *, scorer, loader, config):
    """Describe the first decisive blocker and retain other observed constraints."""
    gaps = set()
    qualified = []
    for instructor in instructors:
        missing = [
            (str(swimmer.swimmer_id), qualification)
            for swimmer in members
            for qualification in _qualification_gaps(swimmer, instructor)
        ]
        gaps.update(missing)
        if not missing:
            qualified.append(instructor)

    blocked_ids = set()
    eligible = []
    for instructor in qualified:
        blocked = {str(s.swimmer_id) for s in members if _notes_block_instructor(s, instructor)}
        blocked_ids.update(blocked)
        if not blocked:
            eligible.append(instructor)

    details = {
        "usable_instructor_count": len(instructors),
        "qualified_instructor_count": len(qualified),
        "eligible_instructor_count": len(eligible),
    }
    if gaps:
        details["requirements"] = [
            {"qualification": qualification, "swimmer_id": str(s.swimmer_id)}
            for s in members for qualification in ("baby", "adult", "adapted")
            if (str(s.swimmer_id), qualification) in gaps
        ]
    if blocked_ids:
        details["blocking_swimmer_ids"] = [str(s.swimmer_id) for s in members if str(s.swimmer_id) in blocked_ids]

    diagnostic = {"reason_details": details, "flag_codes": []}
    if not qualified:
        missing_labels = ", ".join(
            f"{item['qualification']} (swimmer {item['swimmer_id']})" for item in details["requirements"]
        )
        return {
            **diagnostic,
            "reason_code": "qualification_failure",
            "reason": "No usable instructor meets all teaching qualifications for this booking. "
                      f"Requirements: {missing_labels}.",
        }
    if not eligible:
        swimmers = ", ".join(details["blocking_swimmer_ids"])
        return {
            **diagnostic,
            "reason_code": "request_exclusion",
            "reason": "Blocking instructor requests rule out every qualified instructor for this booking. "
                      f"Requests apply to swimmer IDs {swimmers}.",
        }

    competing = [
        {"class_id": str(assignments[i.instructor_id]["class_id"]),
         "match_type": assignments[i.instructor_id]["match_type"]}
        for i in eligible if i.instructor_id in assignments
    ]
    details["competing_assignments"] = sorted(competing, key=lambda match: match["class_id"])
    idle = [i for i in eligible if i.instructor_id not in assignments]
    if not idle:
        if len(assignments) == len(instructors):
            return {
                **diagnostic,
                "reason_code": "capacity_shortage",
                "reason": "All usable instructors are assigned to other bookings.",
            }
        classes = ", ".join(
            f"{match['class_id']} ({_MATCH_LABELS[match['match_type']]})"
            for match in details["competing_assignments"]
        )
        return {
            **diagnostic,
            "reason_code": "competing_assignment",
            "reason": f"All eligible instructors are assigned elsewhere. Competing classes: {classes}.",
        }

    threshold = _resolve_min_auto_assign_score(config)
    if threshold > 0:
        entity = (booking, *members)
        individuals, pairs = ([entity], []) if len(members) == 1 else ([], [entity])
        scores, _ = _compute_class_scores(individuals, pairs, idle, scorer, loader)
        if max(scores.values()) < threshold:
            details["min_auto_assign_score"] = threshold
            return {
                **diagnostic,
                "flag_codes": ["below_min_auto_assign_score"],
                "reason_code": "below_min_auto_assign_score",
                "reason": "No remaining eligible instructor met the minimum auto-assignment score.",
            }

    return {
        **diagnostic,
        "reason_code": "unassigned_with_eligible_instructor",
        "reason": "An eligible instructor remains unassigned. Review this booking and the proposed assignments.",
    }
