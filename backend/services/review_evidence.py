"""Explain reviewed bookings from the inputs of their own run. Reads only, and never ranks anyone.

The reduction that chose a continuity instructor also decides which history state is shown here.
"""

from backend.history_reduction import (
    AMBIGUOUS,
    COUNTED,
    enrollment_rows,
    history_csv,
    history_records,
    reduce_database_history,
)
from backend.history_update import describe
from backend.services.review_actions import corrected_students, history_for
from backend.services.slot_review import rows
from backend.services.weekly_matching import slot_folder
from core import age
from core.reference_values import reference_label
from core.swimmer_types import coerce_swimmer_type_id, is_non_response_swimmer_type

QUALIFICATIONS = {
    "can_teach_babies": "Babies",
    "can_teach_adults": "Adults",
    "can_teach_adapted": "Adapted needs",
}
TRUE = {"1", "1.0", "true", "yes", "y"}


def _yes(value):
    return str(value or "").strip().casefold() in TRUE


def _state(events):
    kinds = {event[0] for event in events}
    if kinds & COUNTED:
        return "counted"
    return next((state for kind, state in (("enrollment", "link"), ("missed", "missed")) if kind in kinds), "unknown")


FALLBACK = {
    "link": "Archive link only. No lesson count.",
    "missed": "Confirmed missed term.",
    "unknown": "Evidence could not be verified.",
}


def _past(key, events, corrected):
    _, iid, term = key
    dated = sorted(e[1] for e in events if e[0] in ("actual", "scheduled", "missed"))
    state = _state(events)
    return dict(
        instructor_id=iid, term=term, state=state,
        evidence=(describe(events) if state == "counted" else "") or FALLBACK.get(state, "Reported lessons"),
        first=dated[0] if dated else None, last=dated[-1] if dated else None,
        covers=sum(e[0] in ("actual", "scheduled") and e[2] == "cover" for e in events), corrected=corrected,
    )


def _inactive(records):
    """Say why recorded lessons leave no current instructor, following the same reduction."""
    regular = any(e[0] in COUNTED and e[2] != "cover" for events in records.values() for e in events)
    if regular:
        return "Two or more missed terms follow the last regular lesson. No current instructor."
    if any(e[0] in COUNTED for events in records.values() for e in events):
        return "Only cover lessons are recorded. Cover lessons do not set a current instructor."
    return "Only missed terms are recorded. No current instructor."


def teaching_history(sid, records, run, review, edits, overridden, source):
    """Describe one swimmer. ``records`` holds the events this run could use, plus archive links."""
    changed = {(e["swimmer_id"], e["instructor_id"], e["session"]): e for e in edits}
    listed = [_past(key, events, overridden or key in changed) for key, events in records.items()]
    if not overridden:
        listed += [
            dict(instructor_id=iid, term=term, state="excluded", evidence="Excluded by staff. Not used for matching.",
                 first=None, last=None, covers=0, corrected=True)
            for (_, iid, term), edit in changed.items() if edit["action"] == "exclude"
        ]
    used = [item for item in listed if item["state"] != "excluded"]
    ordered = bool(used) and all(item["first"] for item in used)
    listed.sort(key=lambda item: (item["term"], item["instructor_id"]))
    listed.sort(key=lambda item: item["last"] or "", reverse=True)
    found = dict(instructor_id=None, counts={}, records=listed, ordered=ordered)
    if run.get("instructor_id"):
        return dict(found, state="confirmed", instructor_id=run["instructor_id"], counts=run["counts"],
                    explanation="Matching treats this as the current instructor.")
    if review:
        return dict(found, state="disputed" if review == AMBIGUOUS else "unverified", explanation=review + ".")
    if any(item["state"] == "link" for item in used):
        return dict(found, state="unverified",
                    explanation="Only archive links are recorded. Without lesson counts, continuity was skipped.")
    if used:
        return dict(found, state="inactive", explanation=_inactive(records))
    if overridden or listed:
        explanation = "Staff removed the recorded history. Continuity does not apply."
    elif source == "none":
        explanation = "No history was chosen for this run. Continuity does not apply."
    else:
        explanation = "The selected history has no record of this swimmer. Continuity does not apply."
    return dict(found, state="absent", explanation=explanation)


def _swimmer(sid, row, booking, types, corrected, history):
    facts = age.assess(row, booking)
    adapted = "required" if _yes(row.get("has_special_needs")) else (
        "none" if (row.get("has_special_needs") or "").strip() else "unknown")
    type_id = coerce_swimmer_type_id(row.get("swimmer_type_id"), types)
    return dict(
        swimmer_id=sid,
        name=" ".join(filter(None, ((row.get(k) or "").strip() for k in ("first_name", "last_name")))),
        dob=facts.born.isoformat() if facts.born else None,
        # Completed months. Allow for the two decimals kept for display.
        age_months=None if facts.shown is None else int(facts.shown * 12 + 0.07),
        age_source=facts.source,
        needs=[name for name, needed in (("baby", facts.needs_baby), ("adult", facts.needs_adult),
                                         ("adapted", adapted != "none")) if needed],
        adapted=adapted,
        personality=None if type_id is None or is_non_response_swimmer_type(type_id, types) else types.get(type_id),
        corrected=sorted(corrected), history=history,
    )


def _slot(root, slot, types, links, edits, source):
    folder = slot_folder(root, slot)
    students = {row["swimmer_id"]: row for row in corrected_students(folder, slot)}
    classes = {row["class_id"]: row for row in rows(folder / "classes.csv")}
    held = slot.get("held_rosters", {})
    members = {cid: held[cid]["ids"] if cid in held else slot["membership"].get(cid, []) for cid in slot["results"]}
    booked = {sid for ids in members.values() for sid in ids}
    corrections = slot.get("corrections", {})
    text = history_for(root, slot)
    runs: dict[str, dict] = {}
    _, reviews = reduce_database_history(text, details=runs, booked=booked)
    records: dict[str, dict] = {sid: {} for sid in booked}
    for key, events in history_records(text).items():
        if key[0] in booked:
            records[key[0]][key] = list(events)
    for key, event in links:
        if key[0] in booked and "history" not in corrections.get(key[0], {}):
            events = records[key[0]].setdefault(key, [])
            if event not in events:
                events.append(event)
    excluded = {(e["swimmer_id"], e["instructor_id"], e["session"]) for e in edits if e["action"] == "exclude"}

    def history(sid):
        own = {key: events for key, events in records[sid].items() if key not in excluded}
        return teaching_history(sid, own, runs.get(sid, {}), reviews.get(sid),
                                [e for e in edits if e["swimmer_id"] == sid],
                                "history" in corrections.get(sid, {}), source)

    return dict(index=slot["index"], bookings={
        cid: [_swimmer(sid, students.get(sid, {}), classes.get(cid, {}), types, corrections.get(sid, {}), history(sid))
              for sid in ids]
        for cid, ids in members.items()
    })


def _profile(row, names, supplied):
    def traits(kind):
        ids = [(row.get(f"{rank}_{kind}_id") or "").strip() for rank in ("primary", "secondary")]
        return [names[kind].get(i, i) for i in dict.fromkeys(filter(None, ids))]

    return dict(
        name=" ".join(filter(None, ((row.get(k) or "").strip() for k in ("first_name", "last_name")))),
        supplied=supplied, captain=_yes(row.get("is_team_captain")),
        qualifications=[label for key, label in QUALIFICATIONS.items() if _yes(row.get(key))],
        # Not recorded is unknown. It is never shown as No.
        unrecorded=[label for key, label in QUALIFICATIONS.items() if not str(row.get(key) or "").strip()],
        colors=traits("color"), styles=traits("style"),
    )


def evidence(root, report, saved=()):
    """Cover every slot with results, including one saved and reopened read-only."""
    types = {row["id"]: row["name"] for row in report["types"]}
    path = root / "links.csv"
    links = [((row["swimmer_id"], row["instructor_id"], row["session"]), ("enrollment", "", "", row["class_id"], ""))
             for row in enrollment_rows(path.read_text(encoding="utf-8") if path.exists() else history_csv([]))]
    results = [slot for slot in report["slots"] if "results" in slot]
    source = report["history_source"]
    slots = [_slot(root, slot, types, links, report.get("history_edits", []), source) for slot in results]
    trait_names = {
        kind: {row[f"{kind}_id"].strip(): reference_label(row, f"{kind}_name") for row in rows(root / file)}
        for kind, file in (("color", "personality_colors.csv"), ("style", "instructor_styles.csv"))
    }
    instructors = {}
    for slot in results:
        for row in rows(slot_folder(root, slot) / "instructors.csv"):
            instructors.setdefault(row["instructor_id"], _profile(row, trait_names, True))
    # Past instructors may no longer be on the supplied list. Name them, but nothing more:
    # a saved profile may have changed since this run.
    known = {str(row["instructor_id"]): row for row in saved}
    past = {item["instructor_id"] for slot in slots for group in slot["bookings"].values()
            for swimmer in group for item in swimmer["history"]["records"]}
    for iid in sorted(past - instructors.keys()):
        row = known.get(iid, {})
        instructors[iid] = _profile({k: row.get(k) for k in ("first_name", "last_name")}, trait_names, False)
    return dict(version=report["version"], source=source, terms=report.get("history_summary", {}).get("terms", []),
                slots=slots, instructors=instructors)
