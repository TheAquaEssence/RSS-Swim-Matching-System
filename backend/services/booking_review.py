"""Review facts shared by first generation and subsequent slot previews."""

from backend.services.evidence_issues import evidence_issues
from core.flags import expand_flag_codes

HELD = {"missing_required_information", "pair_limits"}
ACTIONS = {
    "missing_required_information": "Complete the missing profile fields and regenerate.",
    "pair_limits": "Verify the source booking and current membership.",
    "qualification_failure": "Supply a qualified instructor in a new import.",
    "capacity_shortage": "Preview a swap or supply more qualified staff.",
    "competing_assignment": "Inspect competing bookings and preview a swap.",
}


def draw_issue(instructor, shortage):
    return dict(
        code="shortage_draw",
        level="required",
        text="Missing or conflicting registration term. Review the reproducible booking ID draw before finalizing.",
        facts=[instructor or None, shortage],
        acknowledged=False,
    )


def retain_draw(before, after):
    """Locks can remove the winners from a solve without changing who got a place."""
    draw = before["score_summary"].get("shortage")
    if not draw or draw["term"]:
        return
    results = after["results"]
    if not any(results[cid]["lock"] for cid in draw["selected"]):
        return
    selected = {cid for cid in draw["affected"] if results[cid]["instructor"]}
    current = after["score_summary"].get("shortage")
    if selected != set(draw["selected"]) or (current and not set(current["affected"]) <= set(draw["affected"])):
        return
    after["score_summary"]["shortage"] = draw
    for cid in draw["affected"]:
        booking = results[cid]
        booking["tied"] = True
        booking["issues"] = [i for i in booking["issues"] if i["code"] != "shortage_draw"]
        booking["issues"].append(draw_issue(booking["instructor"], draw))


def issues_for(match):
    issues = []
    iid = match.get("instructor_id")

    def add(code, text, level, facts=None):
        issues.append(dict(code=code, text=text, level=level, facts=[iid, facts], acknowledged=False))

    if not iid:
        code = match["reason_code"]
        action = ACTIONS.get(code, "Preview a qualified alternative.")
        if code == "capacity_shortage" and not match.get("reason_details", {}).get(
            "eligible_instructor_count"
        ):
            action = "Supply qualified staff in a new import."
        add(
            "unassigned",
            match["reason"] + " " + action,
            "block" if code in HELD else "required",
            [code, match.get("reason_details"), match.get("shortage")],
        )
    shortage = match.get("shortage")
    if shortage and not shortage["term"]:
        issues.append(draw_issue(iid, shortage))
    for member in match.get("member_review", []):
        if member["action"]:
            score = member["score"]
            label = member["label"] + (f" ({score:g}%)" if score is not None else "")
            sid = member["swimmer_id"]
            add(
                "fit/" + sid,
                f"{sid} · {label}. {member['action']}.",
                "required" if label.startswith("Priority") else "suggested",
                score,
            )
    codes = set(match.get("flag_codes", []))
    if match.get("continuity_dispute"):
        codes.add("continuity_dispute")
    if codes & {"continuity_dispute", "continuity_capacity_conflict", "continuity_locked"}:
        add(
            "continuity",
            "Continuity dispute. Check competing relationships and locks.",
            "required",
            [match.get("displaced_continuity", match.get("continuity")), match.get("history_facts")],
        )
    for flag in expand_flag_codes(
        sorted(
            codes
            - {
                "non_response_swimmer_type",
                "compatibility_below_50",
                "weak_individual_compatibility",
                "missing_required_information",
                "continuity_dispute",
                "continuity_capacity_conflict",
            }
        )
    ):
        add(
            flag["code"],
            flag["title"] + ". " + flag["description"],
            "suggested" if flag["severity"] != "info" else "info",
            match.get("displaced_continuity"),
        )
    return issues


def expected_bookings(slot):
    """Booked groups, including those held without verified members."""
    membership = slot.get("membership", slot.get("blocked_members", {}))
    return {cid for cid, ids in membership.items() if ids} | set(slot.get("held_rosters", {}))


def build_bookings(slot, payload, choice):
    bookings = {}
    for match in [*payload["matches"], *payload.get("unassigned_groups", [])]:
        cid = match["class_id"]
        held = slot.get("held_rosters", {}).get(cid)
        if not slot["membership"].get(cid) and not held:
            continue
        if held:
            match = dict(match, reason=f"Held for review. {held['reason'][0].upper()}{held['reason'][1:]}.")
        lock = "Keep" if choice.get(cid) == "keep" else ""
        bookings[cid] = dict(
            instructor=match.get("instructor_id", ""),
            name=match.get("instructor_name", ""),
            score=match.get("compatibility_score"),
            members=match.get("member_review", []),
            fit=match.get("review_label", ""),
            origin=match.get("match_type", "unassigned"),
            reason=match["reason"],
            issues=[*issues_for(match), *evidence_issues(slot, cid)],
            lock=lock,
            original=next((a["instructors"] for a in slot.get("existing", []) if a["class_id"] == cid), []),
            decisions=match.get("decision_reasons", []),
            tied=bool(match.get("shortage")),
            history=match.get("history_facts", {}),
            swap=match.get("swap"),
            reason_code=match.get("reason_code", ""),
            missing=match.get("reason_details", {}).get("missing_information", {}),
            eligible=match.get("reason_details", {}).get("eligible_instructor_count"),
            competing=[
                item["class_id"] for item in match.get("reason_details", {}).get("competing_assignments", [])
            ],
        )
    if set(bookings) != expected_bookings(slot):
        raise ValueError("Incomplete booking results. Retry this slot.")
    return bookings


def outstanding(booking, levels):
    return [issue for issue in booking["issues"] if issue["level"] in levels and not issue["acknowledged"]]


def reconcile(before: dict, after: dict) -> dict[str, list]:
    changes: dict[str, list] = {k: [] for k in ("preserved", "reopened", "new", "resolved")}
    for cid, booking in after.items():
        old = {issue["code"]: issue for issue in before[cid]["issues"]}
        for issue in booking["issues"]:
            key = [cid, issue["code"]]
            prior = old.pop(issue["code"], None)
            if not prior:
                changes["new"].append(key)
            elif prior["facts"] != issue["facts"] or prior["text"] != issue["text"]:
                changes["reopened"].append(key)
            elif prior["acknowledged"]:
                issue["acknowledged"] = True
                changes["preserved"].append(key)
        changes["resolved"].extend([cid, code] for code in old)
    return changes


def draft_state(slot):
    if slot["held"] or slot["assigned_groups"] < slot["bookings"]:
        return "Draft · Incomplete"
    return "Draft"


def staff_names(staff):
    return {
        r["instructor_id"]: " ".join(
            (r.get("first_name", ""), r.get("last_name", ""), r["instructor_id"])
        ).strip()
        for r in staff
    }
