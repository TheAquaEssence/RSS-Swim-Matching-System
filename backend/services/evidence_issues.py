"""Turn staged evidence into review issues that follow a booking into every result."""


def _listed(schedule):
    return " ".join(filter(None, (", ".join(schedule["days"]) if isinstance(schedule["days"], list)
                                  else schedule["days"], f"{schedule['start']}–{schedule['end']}")))


def issue(code, text, level, facts):
    return dict(code=code, text=text, level=level, facts=facts, acknowledged=False)


def schedule_issue(entry):
    source, applied = entry["source"], entry["applied"]
    if entry["reason"]:
        return issue(
            "time_adjusted",
            f"Time adjusted. Source {_listed(source)}. Matching uses {_listed(applied)}. "
            f"{entry['reason']} Jackrabbit is unchanged.",
            "required", [source, applied],
        )
    return issue(
        "recurring_days",
        f"One instructor covers every listed weekday: {', '.join(applied['days'])}.",
        "info", applied,
    )


def evidence_issues(slot, cid):
    """Facts hold only what staff reviewed, so an unchanged fact keeps its acknowledgement."""
    issues = []
    if entry := slot.get("schedules", {}).get(cid):
        if not entry["problem"] and (entry["reason"] or len(entry["applied"]["days"]) > 1):
            issues.append(schedule_issue(entry))
    if slot.get("types", {}).get(cid) == "unknown":
        listed = slot.get("listed_sizes")
        issues.append(issue(
            "booking_type_unknown",
            "Purchased booking type unknown. No private priority applies."
            if listed else "This export format cannot verify the purchased booking type. No private priority applies.",
            "suggested" if listed else "info", "unknown",
        ))
    if cid in slot.get("placed", []):
        issues.append(issue("placement_confirmed", "Staff confirmed this placement from Current Classes.", "info",
                            slot.get("membership", {}).get(cid)))
    if linked := slot.get("linked_instructors", {}).get(cid):
        listed = [iid for item in slot.get("existing", []) if item["class_id"] == cid for iid, _ in item["instructors"]]
        text = (f"Instructor sources disagree. Classes lists {', '.join(listed) or 'no instructor'} and an active "
                f"enrollment link lists {', '.join(linked)}. The Classes assignment is used and the link gives no preference.")
        if "Reassign set automatically" in slot.get("conflicts", {}).get(cid, ""):
            text += " The Classes instructor is outside the confirmed pool, so this booking was reassigned."
        issues.append(issue("assignment_disagreement", text, "suggested", [listed, linked]))
    for code, text, facts in slot.get("evidence", {}).get(cid, []):
        issues.append(issue(code, text, "suggested", facts))
    return issues
