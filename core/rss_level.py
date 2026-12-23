"""Choose the RSS level a swimmer is learning for one booking.

Evidence keeps every candidate. A booked class name can only support a provisional
level, never a completed one, and a level is never inferred by promotion.
"""

import json
import re
from dataclasses import dataclass

from core.program import is_rss

LEVELS = range(1, 13)
_NUMBER = r"\d{1,2}(?!\d)(?!:\d)(?!\s*[ap]\.?m\b)"
_NAMED = re.compile(
    rf"\b(?:RSS|Ready\s*Set\s*Swim)[\s\-–—:#]*(?:levels?|lvl|l)?[\s.\-–—:#]*({_NUMBER}"
    rf"(?:\s*(?:/|,|&|\+|and|or|to|-|–|—)\s*(?:(?:RSS|Ready\s*Set\s*Swim)\s*)?{_NUMBER})*)",
    re.IGNORECASE,
)
_LABEL = re.compile(r"(RSS|Ready\s*Set\s*Swim)?[\s\-–—:]*(?:level|lvl)?\s*(\d{1,2})", re.IGNORECASE)

HOLDS = {
    "unconfirmed": "current RSS unconfirmed",
    "incomplete": "RSS capture incomplete",
    "multiple": "multiple unfinished RSS levels",
    "completed": "completed RSS only",
    "non_rss": "non-RSS evidence",
    "no_parent": "no parent skill records",
    "conflict": "current RSS conflicts with booking",
    "pair": "RSS evidence could change pair eligibility",
}


@dataclass(frozen=True)
class Level:
    """`possible` lists each level the evidence still supports for pair checks."""

    level: int | None
    source: str
    possible: tuple[int, ...] = ()
    hold: str = ""

    @property
    def review(self):
        return HOLDS[self.hold] if self.hold else ""

    @property
    def options(self):
        return ",".join(map(str, self.possible))


def named_levels(name):
    """Every RSS level a class name states, ignoring times and ages."""
    return {int(n) for match in _NAMED.findall(name or "") for n in re.findall(r"\d{1,2}", match)}


def booked_level(name):
    levels = named_levels(name)
    return next(iter(levels)) if len(levels) == 1 and levels <= set(LEVELS) else None


def record_level(program, label):
    """Read a parent record. None is another program, zero is an unreadable RSS label."""
    match = _LABEL.fullmatch((label or "").strip())
    if match and (match[1] or is_rss(program)):
        return int(match[2]) if int(match[2]) in LEVELS else 0
    return 0 if is_rss(program) or named_levels(label) else None


def pack_skills(skills):
    """Keep parent levels, states and class links. Labels and dates stay in staged evidence."""
    records = []
    for item in skills.records if skills else ():
        if item.is_subskill:
            continue
        level = record_level(item.program, item.level_label)
        attained = item.date_attained.status
        state = ("unknown" if attained not in ("captured", "blank") or level == 0
                 else "attained" if attained == "captured"
                 else "started" if item.date_started.status in ("captured", "failed") else "unstarted")
        records.append([level, "other" if level is None else state, item.class_id or ""])
    return json.dumps({"capture": skills.status if skills else "not_captured", "records": records},
                      separators=(",", ":"))


def unpack(value):
    try:
        data = json.loads(value) if value else None
    except (ValueError, RecursionError):
        data = None
    return data if isinstance(data, dict) and {"capture", "records"} <= data.keys() else None


def resolve(evidence, class_id, class_name):
    """Apply Decision 29 to one swimmer and booking."""
    if evidence is None:
        return Level(None, "unverified", hold="unconfirmed")
    booked = booked_level(class_name)
    named = named_levels(class_name)
    records = evidence["records"]
    unfinished = {level for level, state, _ in records if level and state in ("started", "unstarted")}
    linked = {level for level, state, cid in records
              if level and state in ("started", "unstarted") and cid == class_id}
    active = {level for level, state, _ in records if level and state == "started"} | linked

    def provisional(source, *others):
        return Level(booked, source, tuple(sorted({booked, *others})))

    if evidence["capture"] not in ("complete", "empty") or any(state == "unknown" for _, state, _ in records):
        failed = "not_captured" if evidence["capture"] == "not_captured" else "failed"
        if booked:
            return provisional(f"booked_{failed}", *active)
        return Level(None, failed, tuple(sorted(active)), "incomplete")
    if not active:
        if unfinished:
            if booked in unfinished:
                return provisional("booked_candidate", *unfinished)
            return Level(None, "candidates", tuple(sorted(unfinished)), "multiple")
        if any(state == "attained" for _, state, _ in records):
            return provisional("booked_completed") if booked else Level(None, "completed", hold="completed")
        if records:
            return Level(None, "other", hold="non_rss")
        # A complete history can contain only subskills, which pack_skills omits.
        if evidence["capture"] != "empty":
            return Level(None, "no_parent", hold="no_parent")
        return provisional("booked_empty") if booked else Level(None, "empty", hold="unconfirmed")
    if len(active) == 1:
        level, = active
        if booked and booked != level:
            return provisional("booked_conflict", level)
        if named and level not in named:
            return Level(None, "conflict", (level,), "conflict")
        return Level(level, "active", (level,))
    candidates = tuple(sorted(active))
    if len(linked) == 1:
        level, = linked
        if named and named != {level}:
            return Level(None, "conflict", tuple(sorted({level} | (named & set(LEVELS)))), "conflict")
        return Level(level, "linked", (level,))
    if not linked and booked in active:
        return provisional("booked_candidate", *candidates)
    return Level(None, "candidates", candidates, "multiple")


def pair_outcome(first, second, limit):
    """Compare every supported level: all pass, some pass, or none pass."""
    if not first.possible or not second.possible:
        return "unknown"
    results = {abs(a - b) <= limit for a in first.possible for b in second.possible}
    return "mixed" if len(results) == 2 else "within" if results == {True} else "over"


def resolve_booking(members, limit=1):
    """Hold both partners when a provisional choice alone would decide the pair rule."""
    if len(members) != 2:
        return members
    first, second = members.values()
    if None in (first.level, second.level):
        return members
    outcome = pair_outcome(first, second, limit)
    if outcome != "mixed":
        return members
    return {sid: Level(None, item.source, item.possible, "pair") if len(item.possible) > 1 else item
            for sid, item in members.items()}


def describe(source, level, options=""):
    """Say where a provisional level came from. Empty for confirmed evidence."""
    others = [o for o in options.split(",") if o and o != str(level)]
    lead = f"Provisional RSS {level} from booked class. "
    alternatives = "RSS " + ", ".join(others)
    return {
        "booked_empty": lead + "No skill records found.",
        "booked_completed": lead + "All recorded RSS levels are complete.",
        "booked_failed": lead + "Data capture failed for skill records."
                         + (f" Partial evidence shows {alternatives}." if others else ""),
        "booked_not_captured": lead + "Skill records were not captured.",
        "booked_conflict": lead + f"Skill records show active {alternatives}.",
        "booked_candidate": lead + f"Other unfinished levels: {alternatives}." if others
                            else lead + "This level is not started in skill records.",
    }.get(source, "")
