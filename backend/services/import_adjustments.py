"""Apply explicit staff confirmations by staging again, keeping unaffected slots."""

import hashlib
import json
import re
import shutil
from typing import Literal, NotRequired, TypedDict

from backend.history_reduction import history_records
from backend.services import review_actions
from backend.services.booking_scope import clock
from backend.services.run_history import Edit, merge_edits
from backend.services.weekly_matching import slot_folder
from core.roster_scope import DAYS

KEPT = ("results", "stale", "finalized", "changes", "invalid", "review_state", "score_summary", "decisions",
        "held", "shortage", "other_unassigned", "assigned_groups", "exported", "messages", "status",
        "previous_status", "choices", "conflicts", "options", "corrections",
        "export_version", "review_changes")


class Time(TypedDict):
    days: list[str]
    start: str


class Adjustment(TypedDict):
    version: str
    uniform: NotRequired[list[str]]
    times: NotRequired[dict[str, Time | None]]
    placements: NotRequired[dict[str, list[str]]]
    lessons: NotRequired[list[str]]
    profiles: NotRequired[dict[str, dict[str, Literal["stored", "incoming"] | None]]]
    save_profiles: NotRequired[bool]
    history: NotRequired[list[Edit]]


def merge(existing, body, staff_review=(), swimmers=None):
    """A null time returns that booking to its source value."""
    merged = {key: dict(existing.get(key, {})) for key in ("times", "placements")}
    merged["lessons"] = sorted(set(existing.get("lessons", [])) | set(body.get("lessons", [])))
    uniform = set(existing.get("uniform", [])) | set(body.get("uniform", []))
    merged["uniform"] = sorted(uniform - body.get("times", {}).keys())
    merged["profiles"] = {iid: dict(fields) for iid, fields in existing.get("profiles", {}).items()}
    for cid, value in body.get("times", {}).items():
        if value is None:
            merged["times"].pop(cid, None)
            continue
        if (not value["days"] or not set(value["days"]) <= set(DAYS) or len(set(value["days"])) != len(value["days"])
                or not re.fullmatch(r"[0-9]{2}:[0-9]{2}", value["start"])
                or clock(value["start"]) is None or clock(value["start"]) > 23 * 60 + 30):
            raise ValueError("Choose at least one weekday and a valid 24-hour start time.")
        merged["times"][cid] = value
    for cid, ids in body.get("placements", {}).items():
        if ids:
            merged["placements"][cid] = ids
        else:
            merged["placements"].pop(cid, None)
    disputed = {(item["instructor_id"], c["field"]) for item in staff_review for c in item["conflicts"]}
    for iid, fields in body.get("profiles", {}).items():
        for field, choice in fields.items():
            if (iid, field) not in disputed:
                raise ValueError("Choose a conflicting field shown in this import.")
            chosen = merged["profiles"].setdefault(iid, {})
            if choice is None:
                chosen.pop(field, None)
            else:
                chosen[field] = choice
    merged["history"] = merge_edits(existing.get("history", []), body.get("history", []), swimmers)
    return merged


def profile_updates(staff_review, choices):
    """Return only filled blanks and explicitly chosen file values, by instructor."""
    updates = {}
    for item in staff_review:
        iid = item["instructor_id"]
        fields = dict(item["filled"])
        fields.update({c["field"]: c["incoming"] for c in item["conflicts"]
                       if choices.get(iid, {}).get(c["field"]) == "incoming"})
        if fields:
            updates[iid] = fields
    return updates


def slot_history(root):
    """Group this run's history by swimmer, so one correction affects only that swimmer's slots."""
    path = root / "history.csv"
    grouped: dict[str, list] = {}
    if path.exists():
        for (sid, iid, term), events in sorted(history_records(path.read_text(encoding="utf-8-sig")).items()):
            grouped.setdefault(sid, []).append([iid, term, events])
    return grouped


def signature(root, slot, history):
    """Compare everything a completed result relied on, not its position in the list."""
    if "membership" not in slot:
        return None
    folder = slot_folder(root, slot)
    digest = hashlib.sha256()
    for name in ("classes.csv", "instructors.csv"):
        digest.update(hashlib.sha256((folder / name).read_bytes()).digest())
    # Blocks are compared separately, because one saved here also appears in a fresh import.
    students = [dict(row, blocked_instructors="") for row in review_actions.rows(folder / "swimmers.csv")]
    digest.update(json.dumps(students, sort_keys=True).encode())
    facts = [slot.get(k) for k in ("weekdays", "start", "end", "date", "through", "term", "schedules",
                                   "held_rosters", "types", "placed")]
    facts.append([history.get(sid) for sid in sorted({sid for ids in slot["membership"].values() for sid in ids})])
    digest.update(json.dumps(facts, sort_keys=True).encode())
    return digest.hexdigest()


def carry_over(current, fresh):
    """Move reviewed slots whose inputs did not change. Never replace a finalized one."""
    old, new = current["report"], fresh["report"]
    before, after = slot_history(current["root"]), slot_history(fresh["root"])
    match = {signature(fresh["root"], slot, after): slot for slot in new["slots"] if "membership" in slot}
    for slot in old["slots"]:
        if not (slot.get("results") or slot.get("corrections") or slot.get("options")):
            continue
        target = match.get(signature(current["root"], slot, before))
        if target is None:
            if slot.get("finalized"):
                raise ValueError(f"Slot {slot['index'] + 1} is finalized. This change would alter it.")
            continue
        if slot.get("finalized"):
            target["blocks"] = slot.get("blocks", {})
        elif slot.get("blocks", {}) != target.get("blocks", {}):
            continue
        source, folder = slot_folder(current["root"], slot), slot_folder(fresh["root"], target)
        for path in source.iterdir():
            if path.is_file() and not (folder / path.name).exists():
                shutil.copyfile(path, folder / path.name)
        target.update({key: slot[key] for key in KEPT if key in slot})
        for change in target.get("changes", []):
            change["slot"] = target["index"]
        if target["status"] == "ready":
            target["status"] = target.pop("previous_status", "unprocessed")
    retained = [slot for slot in new["slots"] if slot.get("results")]
    if retained:
        new["phase"] = "finished"
        fresh["inputs"] = review_actions.fingerprint(fresh["root"], new["slots"], fresh["profiles"])
    dropped = sum(bool(slot.get("results")) for slot in old["slots"]) - len(retained)
    new["replaced"] = dropped
