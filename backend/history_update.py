"""Plan a confirmed teaching-history update. Stored values change only where staff chose the new one."""

import hashlib
import json
from collections import Counter

LESSONS = {"actual", "scheduled"}
DATED = LESSONS | {"missed"}
PROPOSAL = ("proposal", "", "", "", "")


def stored_events(row):
    """Return one stored relationship as the same events a history file supplies."""
    if row["evidence"]:
        return [tuple(event) for event in json.loads(row["evidence"])]
    if row["source"] in ("solver", "jackrabbit_import") or row["num_sessions"] is None:
        kind = "proposal" if row["source"] == "solver" else "enrollment"
        return [(kind, "", "", row["class_id"] or "", "")]
    return [("reported", "", "", "", str(row["num_sessions"]))]


def columns(events):
    """A lone reported count keeps its own column. Everything else is stored as evidence."""
    events = sorted(events)
    if len(events) == 1 and events[0][0] == "reported":
        return int(events[0][4]), None
    return None, json.dumps(events)


def describe(events):
    counts = Counter(event[0] for event in events)
    parts = [f"{event[4]} reported lessons" for event in events if event[0] == "reported"]
    parts += [f"{counts[kind]} dated {kind} lessons" for kind in ("actual", "scheduled") if counts[kind]]
    if estimated := sum(int(event[4] or 0) for event in events if event[0] == "estimated" and event[2] != "shared"):
        parts.append(f"about {estimated} lessons, estimated from past classes")
    return ", ".join(parts)


def plan(records, stored, decisions=None):
    """Compare incoming evidence with stored rows.

    Returns ``(outcomes, final)``. ``final`` maps each changed relationship to
    its full set of events, so an unresolved conflict never appears in it.
    ``stored`` maps relationship keys to dictionaries with ``events``,
    ``origin`` and ``verified``.
    """
    decisions = decisions or {}
    outcomes: list[dict] = []
    final: dict[tuple, set] = {}

    def events_of(key):
        return final.get(key, set(stored.get(key, {}).get("events", ())))

    def settle(key, kind, old_text, new_text, owner):
        """Record one conflict and return True only when staff chose the incoming value."""
        verified = stored.get(owner, {}).get("verified", "")
        # Bind a choice to the exact evidence and verification seen in preview.
        facts = json.dumps([*key, kind, old_text, new_text, verified, sorted(events_of(owner)), sorted(records[key])])
        identity = hashlib.sha256(facts.encode()).hexdigest()[:16]
        choice = decisions.get(identity)
        if verified:
            # Bulk actions send "incoming". Only a row-level confirmation can replace this count.
            choice = {"confirm_verified": "incoming", "stored": "stored"}.get(choice)
        outcomes.append(dict(
            id=identity, status={"incoming": "use_incoming", "stored": "kept"}.get(choice, "conflict"),
            swimmer_id=key[0], instructor_id=key[1], session=key[2], kind=kind, stored=old_text, incoming=new_text,
            origin=stored.get(owner, {}).get("origin", ""), verified=verified))
        return choice == "incoming"

    starts: dict[tuple, list] = {}
    for key, row in stored.items():
        for event in row["events"]:
            if event[0] in DATED:
                starts.setdefault((key[0], event[1]), []).append((key, event))

    for key, incoming in sorted(records.items()):
        before = events_of(key)
        measured = {e for e in before if e[0] in LESSONS or e[0] == "reported"}
        counts = {e for e in incoming if e[0] == "reported"}
        lessons = {e for e in incoming if e[0] in LESSONS}
        added, removed, asked = set(), set(), len(outcomes)
        added |= {e for e in incoming if e[0] not in DATED and e[0] != "reported"} - before

        # One relationship and term keeps one kind of measure. Never sum overlapping counts.
        old_counts = {e for e in measured if e[0] == "reported"}
        clash = (counts and measured and not counts <= old_counts) or (lessons and old_counts)
        blocked = False
        if clash:
            kind = "count" if counts and old_counts else "measure"
            new = counts or lessons
            if settle(key, kind, describe(sorted(measured)), describe(sorted(new)), key):
                removed |= measured if counts else old_counts
                added |= counts
            else:
                blocked = True
        else:
            added |= counts - before

        for event in sorted(e for e in incoming if e[0] in DATED):
            if blocked and event[0] in LESSONS:
                continue
            kind, start, role, cid, _ = event
            rivals = [(other, old) for other, old in starts.get((key[0], start), ())
                      if (other[1:], old[2], old[0] == "missed") != (key[1:], role, kind == "missed")
                      and old in events_of(other)]
            if rivals:
                texts = sorted({f"{old[0]} {old[2]} · instructor {other[1]} · {other[2]}" for other, old in rivals})
                if not settle(key, "event", f"{start} " + "; ".join(texts),
                              f"{start} {kind} {role} · instructor {key[1]} · {key[2]}", rivals[0][0]):
                    continue
                for other, old in rivals:
                    if other == key:
                        removed.add(old)
                    else:
                        final[other] = events_of(other) - {old}
            if event not in before:
                added.add(event)

        # A competing event may have been kept after the measure choice.
        # Never erase the count if no replacement lesson actually survives.
        if lessons and not (added & lessons):
            removed -= old_counts
        if added or removed:
            final[key] = (before - removed) | added
        if len(outcomes) == asked:
            known = any(e != PROPOSAL and e[0] != "proposal" for e in before)
            outcomes.append(dict(id="", status="duplicate" if not added else "added" if known else "new",
                                 swimmer_id=key[0], instructor_id=key[1], session=key[2], kind="", stored="",
                                 incoming=describe(sorted(incoming)) or "archive link only"))
    return outcomes, final
