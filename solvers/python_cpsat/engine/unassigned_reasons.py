"""Explain completed fixed-roster proposals using the pool from the same run."""

from .fixed_class_workflow import _compute_class_scores
from .hard_constraints import instructor_qualification_gaps
from .qualifications import PERMISSIONS
from .phase2_cpsat import _resolve_min_auto_assign_score


_MATCH_LABELS = {
    "pre-assigned": "kept",
    "continuity": "preserved for continuity",
    "compatibility": "newly matched",
}


def diagnose_fixed_booking(booking, members, instructors, assignments, *, scorer, loader, config):
    """Describe the first decisive blocker and retain other observed constraints."""
    gaps = set()
    qualified = []
    unverified = []
    blocked = []
    for instructor in instructors:
        missing = [
            (str(swimmer.swimmer_id), qualification)
            for swimmer in members
            for qualification in instructor_qualification_gaps(swimmer, instructor)
        ]
        refused = any(gap == "blocked" for _, gap in missing)
        missing = [item for item in missing if item[1] != "blocked"]
        if refused and not missing:
            blocked.append(str(instructor.instructor_id))
            continue
        gaps.update(missing)
        if not missing:
            qualified.append(instructor)
        elif not refused and all(getattr(instructor, PERMISSIONS[gap]) is None for _, gap in missing):
            # Confirming these unknown permissions could staff the booking.
            unverified.append({"instructor_id": str(instructor.instructor_id),
                               "qualifications": sorted({gap for _, gap in missing})})

    details = {
        "usable_instructor_count": len(instructors),
        "qualified_instructor_count": len(qualified),
        "eligible_instructor_count": len(qualified),
    }
    if gaps:
        details["requirements"] = [
            {"qualification": qualification, "swimmer_id": str(s.swimmer_id)}
            for s in members for qualification in ("baby", "adult", "adapted")
            if (str(s.swimmer_id), qualification) in gaps
        ]

    if blocked:
        details["blocked_instructors"] = sorted(blocked)
    refusal = f" Staff blocked instructor {', '.join(sorted(blocked))} for this booking." if blocked else ""

    diagnostic = {"reason_details": details, "flag_codes": []}
    if not instructors:
        return {**diagnostic, "reason_code": "capacity_shortage",
                "reason": "No usable instructors are available for this slot."}
    if not qualified:
        missing_labels = ", ".join(
            f"{item['qualification']} (swimmer {item['swimmer_id']})" for item in details.get("requirements", ())
        )
        unknown = ""
        if unverified:
            details["unverified_instructors"] = unverified
            unknown = " Permission unknown: " + ", ".join(
                f"instructor {item['instructor_id']} ({', '.join(item['qualifications'])})" for item in unverified
            ) + ". Confirm it to consider them."
        return {
            **diagnostic,
            "reason_code": "qualification_failure",
            "reason": ("No usable instructor meets all teaching qualifications for this booking. "
                       f"Requirements: {missing_labels}.{unknown}{refusal}" if gaps else
                       "Every qualified instructor is blocked for this booking." + refusal),
        }
    competing = [
        {"class_id": str(assignments[i.instructor_id]["class_id"]),
         "match_type": assignments[i.instructor_id]["match_type"]}
        for i in qualified if i.instructor_id in assignments
    ]
    details["competing_assignments"] = sorted(competing, key=lambda match: match["class_id"])
    idle = [i for i in qualified if i.instructor_id not in assignments]
    if not idle:
        if len(assignments) == len(instructors):
            return {
                **diagnostic,
                "reason_code": "capacity_shortage",
                "reason": "All usable instructors are assigned to other bookings." + refusal,
            }
        classes = ", ".join(
            f"{match['class_id']} ({_MATCH_LABELS[match['match_type']]})"
            for match in details["competing_assignments"]
        )
        return {
            **diagnostic,
            "reason_code": "competing_assignment",
            "reason": f"All eligible instructors are assigned elsewhere. Competing classes: {classes}.{refusal}",
        }

    threshold = _resolve_min_auto_assign_score(config)
    if threshold > 0:
        entity = (booking, *members)
        individuals, pairs = ([entity], []) if len(members) == 1 else ([], [entity])
        scores, _ = _compute_class_scores(individuals, pairs, idle, scorer, loader)
        if all(score is not None and score < threshold for score in scores.values()):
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
