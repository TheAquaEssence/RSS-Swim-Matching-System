"""Describe decisions using measured values and known codes, never source prose."""

from core.flags import FLAG_CODES
from core.program import PROGRAM_MESSAGES, PROGRAM_REVIEW

RESOLUTION = (
    "reason",
    "eligible",
    "free",
    "competing_bookings",
    "locked_bookings",
    "next_step",
)
ANALYSIS = (
    "swimmer_1_score",
    "swimmer_2_score",
    "compatibility",
    "review",
    "continuity",
    "decisions",
    "warnings",
)
FINDINGS = {
    "Pending": ("Not yet processed", "Review slot selection and generate this slot."),
    "Failed": (
        "Generation failed or was interrupted",
        "Check inputs and retry this slot.",
    ),
    "Blocked": (
        "Invalid booking or slot inputs",
        "Check membership, dates and overlapping slots at the source.",
    ),
    "Unsupported": (
        "Unsupported program",
        "Check CAT 1 and the class title. Only private or semi-private RSS lessons are supported.",
    ),
    "missing_required_information": (
        "Missing required information",
        "Complete missing records and regenerate.",
    ),
    "pair_limits": (
        "Previously held pair",
        "Verify both profiles and correct the source booking.",
    ),
    "qualification_failure": (
        "No qualified instructor",
        "Verify qualifications or supply eligible staff.",
    ),
    "below_min_auto_assign_score": (
        "Below the assignment threshold",
        "Preview eligible alternatives.",
    ),
    "unassigned_with_eligible_instructor": (
        "Eligible staff remain free",
        "Preview eligible alternatives.",
    ),
}
ORIGINS = {
    "compatibility": "Matched for compatibility within slot priorities",
    "continuity": "Preserved continuity",
    "pre-assigned": "Kept existing assignment",
    "Manual choice": "Manual choice after preview",
    "Staff lock": "Protected by staff",
}


EVIDENCE = {
    "age": "Check age evidence",
    "pair_age": "Check the age difference between booked swimmers",
    "support": "Restricted staffing. Check the source evidence",
    "assignment_disagreement": "Check conflicting assignment sources",
    "time_adjusted": "Lesson time adjusted. Check the source time",
    "booking_type_unknown": "Purchased booking type unknown. No private priority",
    "placement_confirmed": "Placement confirmed by staff",
    "recurring_days": "One instructor covers every listed weekday",
}


def missing_fields(entry):
    allowed = {
        "age",
        "first_name",
        "last_name",
        "has_special_needs",
        "swimmer_record",
        "available_instructors",
    }
    return ", ".join(
        sorted(
            {
                f
                for fields in entry.get("missing", {}).values()
                for f in fields
                if f in allowed
            }
        )
    )


def resolution(row, slot, entry):
    if slot.get("stale"):
        row.update(
            reason="Invalid after correction"
            if row["status"] == "Held"
            else "Outdated after correction",
            next_step="Review corrected inputs and regenerate this slot.",
        )
        return
    if row["instructor_id"]:
        row["reason"] = ORIGINS.get(entry["origin"], "Assigned by staff")
        return
    code = entry.get("reason_code") or row["status"]
    reason, action = FINDINGS.get(
        code, ("Unresolved booking", "Check inputs and preview eligible alternatives.")
    )
    if not entry and slot.get("problem") in PROGRAM_MESSAGES:
        reason = PROGRAM_MESSAGES[slot["problem"]]
        if slot["problem"] in PROGRAM_REVIEW:
            action = "Check CAT 1 and the title in Slot matching. Confirm RSS only for this booking."
    if code == "missing_required_information" and (fields := missing_fields(entry)):
        reason += " · " + fields.replace(
            "has_special_needs", "teaching eligibility"
        ).replace("_", " ")
    if not entry and slot.get("overlaps"):
        reason += ". Overlapping times detected"
        action = "Review overlapping slot selections before generating."
    if (
        not entry
        and row["class_id"] in slot.get("conflicts", {})
        and row["status"] == "Blocked"
    ):
        reason, action = (
            "Keep choice is invalid",
            "Review the existing assignment and verify eligibility.",
        )
    eligible = entry.get("eligible")
    if eligible is not None:
        competing = entry["competing"]
        locked = [cid for cid in competing if slot["results"][cid]["lock"]]
        row.update(
            eligible=eligible,
            free=eligible - len(competing),
            competing_bookings=", ".join(competing),
            locked_bookings=", ".join(locked),
        )
        if code in ("capacity_shortage", "competing_assignment"):
            reason = (
                "All eligible instructors are occupied"
                if eligible
                else "No usable staff"
            )
            action = "Review the supplied instructor pool and preview alternatives."
            if locked:
                reason += ". Protected assignments reserve eligible staff"
                action = "Review locks and preview feasible changes before reassigning."
    row.update(reason=reason, next_step=action)


def percent(n):
    return "Unassessed" if n is None else f"{n:.1f}%"


def decisions(entry):
    for fact in entry.get("decisions", []):
        if fact["code"] == "fairness":
            message = (
                f"Fairness raised the lowest score from {percent(fact['original_minimum'])} "
                f"to {percent(fact['minimum'])}. Slot average {percent(fact['maximum_average'])} "
                f"to {percent(fact['average'])}."
            )
        elif fact["code"] == "familiarity":
            message = (
                f"Familiarity within {fact['threshold']} points of the best feasible score "
                f"(gap {fact['gap']:g} points)."
            )
        elif fact["code"] == "familiarity_reassignment":
            message = "Reassigned to preserve familiarity elsewhere in the slot."
        else:
            continue
        yield (
            message
            + f" Alternative {fact['alternative_instructor_id']} ({percent(fact['alternative_score'])})."
        )
    if entry.get("tied"):
        yield "Equal priority for limited staff. Review tied bookings before confirming."


def continuity(entry):
    units = {
        "actual": "lessons taught",
        "scheduled": "scheduled slots",
        "reported": "reported lessons",
        "estimated": "estimated lessons",
    }
    for sid, history in entry["history"].items():
        iid = history["instructor_id"]
        counts = ", ".join(
            f"{history['counts'][k]} {label}"
            for k, label in units.items()
            if k in history["counts"]
        )
        outcome = "Preserved" if iid == entry["instructor"] else "Displaced"
        if history.get("backup"):
            outcome = "Backup used" if iid == entry["instructor"] else "Backup not used"
        yield f"{outcome} · swimmer {sid} with instructor {iid} · {counts}"


def warnings(entry):
    for issue in entry["issues"]:
        code = issue["code"]
        if code.startswith("fit/"):
            sid = code[4:]
            member = next(m for m in entry["members"] if m["swimmer_id"] == sid)
            label = sid + " · " + member["label"]
        elif code == "unassigned":
            label = "Unassigned"
        elif code == "shortage_draw":
            label = "Missing or conflicting registration term. Reproducible booking ID draw."
        elif code == "continuity":
            label = "Continuity dispute. Review competing relationships and locks."
        elif code == "pre_assigned_instructor" and entry["origin"] != "pre-assigned":
            label = "Protected during regeneration"
        elif kind := EVIDENCE.get(code.split("/")[0]):
            label = kind
        elif code == "continuity_blocked_by_staff":
            label = "Past instructor blocked by staff"
        elif code.startswith("continuity_blocked_by_") or "adapted" in code:
            label = "Check instructor qualifications"
        elif code in {
            "continuity_displaced_for_coverage",
            "continuity_displaced",
            "continuity_locked",
            "continuity_unavailable",
            "partial_continuity",
            "insufficient_teaching_history",
            "ambiguous_teaching_history",
            "forced_assignment",
            "uneven_pair_fit",
            "manual_policy_review_required",
            "continuity_pairing_conflict",
            "default_instructor_profile",
            "pre_assigned_instructor",
            "below_min_auto_assign_score",
        }:
            label = FLAG_CODES[code]["title"] + ". " + FLAG_CODES[code]["description"]
        else:
            continue
        level = "Acknowledged" if issue["acknowledged"] else issue["level"].capitalize()
        yield level + " · " + label


def analysis(row, slot, entry):
    if not entry or slot.get("stale"):
        return
    scores = {m["swimmer_id"]: m["score"] for m in entry["members"]}
    for n in (1, 2):
        key = f"swimmer_{n}"
        sid = row.get(key + "_id")
        if sid in scores:
            row[key + "_score"] = percent(scores[sid])
    if row["instructor_id"]:
        row["compatibility"] = percent(entry["score"])
    row.update(
        review=entry["fit"],
        continuity=" | ".join(continuity(entry)),
        decisions=" ".join(decisions(entry)),
        warnings=" | ".join(warnings(entry)),
    )
