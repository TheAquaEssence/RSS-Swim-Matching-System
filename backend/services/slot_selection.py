"""Detect recurring slots without inventing an occurrence or a shift schedule."""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

from backend.jackrabbit_bundle import CLASSES_FILE, FILE_HEADERS
from backend.jackrabbit_roster import scope_links
from backend.services.booking_scope import converted_rows, scope_bookings, show
from backend.weekly_pilot import DAYS, PilotSlot
from core.program import PROGRAM_MESSAGES, PROGRAM_REVIEW


def enrollment_groups(links):
    """Retain active membership even when a slot cannot enter matching."""
    groups = defaultdict(dict)
    for link in links:
        if link["status"].strip().lower() == "active":
            sid = link["swimmer_id"].strip()
            groups[link["class_id"].strip()][sid if sid.isascii() and sid.isdigit() else "Unknown"] = None
    return {cid: list(ids) for cid, ids in groups.items()}


@dataclass
class Booked:
    cid: str
    rows: list
    schedule: object
    first: dict = field(default_factory=dict)
    last: str = ""
    term: str = ""
    problem: str = ""
    kind: str = ""

    def joins(self, other):
        """Same time, term and window on a weekday both bookings use."""
        shared = self.first.keys() & other.first.keys()
        return (bool(shared) and (self.schedule.start, self.term, self.last) ==
                (other.schedule.start, other.term, other.last)
                and all(self.first[day] == other.first[day] for day in shared))


def _booked(cid, rows, schedule, issue):
    row = rows[0]
    item = Booked(cid, rows, schedule, last=row["end_date"], term=row["session"])
    if issue:
        item.problem, item.kind = PROGRAM_MESSAGES[issue], issue
    elif schedule.problem:
        item.problem, item.kind = schedule.problem, "time"
    try:
        start, last = date.fromisoformat(row["start_date"]), date.fromisoformat(row["end_date"])
        for day in schedule.days:
            occurs = start + timedelta(days=(DAYS.index(day) - start.weekday()) % 7)
            if occurs <= last:
                item.first[day] = occurs.isoformat()
        if not item.term or not schedule.days or len(item.first) != len(schedule.days):
            raise ValueError
    except (ValueError, OverflowError):
        if not item.problem:
            item.problem = "Verify the registration period and applicable dates."
            item.kind = "period"
    return item


def _slots(items):
    """Bookings that all meet on a common weekday compete in one slot.

    A Monday class and a Wednesday class never compete, even when a third class
    covers both days. Those stay separate and are shown as overlapping.
    """
    pending = list(items)
    while pending:
        group = [pending.pop(0)]
        for item in group:
            linked = [other for other in pending if item.joins(other)]
            group.extend(linked)
            pending = [other for other in pending if other not in linked]
        if all(a.joins(b) for i, a in enumerate(group) for b in group[i + 1:]):
            yield group
            continue
        exact = defaultdict(list)
        for item in group:
            exact[tuple(item.first.items())].append(item)
        yield from exact.values()


def detect_slots(bundle, pool, adjustments=None):
    scope = scope_bookings(bundle, adjustments)
    rows, warnings = converted_rows(scope, FILE_HEADERS[CLASSES_FILE], bundle.staging is not None)
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["class_id"]].append(row)
    if not grouped:
        raise ValueError("No active classes found.")
    booked = []
    for cid, members in grouped.items():
        if len({(r["start_date"], r["end_date"], r["session"], r["cat_1"]) for r in members}) > 1:
            raise ValueError("Conflicting registration periods or times for one class.")
        booked.append(_booked(cid, members, scope.schedules[cid], scope.program_issues.get(cid)))
    groups = [*_slots([b for b in booked if not b.problem]), *([b] for b in booked if b.problem)]

    def order(group):
        item = group[0]
        starts = min((min(b.first.values()) for b in group if b.first), default=item.rows[0]["start_date"])
        return (starts, -1 if item.problem else item.schedule.start, item.last, item.term, item.cid)

    links = defaultdict(list)
    for link in scope.links:
        links[link["class_id"].strip()].append(link)
    slots = []
    for index, group in enumerate(sorted(groups, key=order)):
        first, item = group[0], group[0].schedule
        ids = [b.cid for b in group]
        members = [link for cid in ids for link in links[cid]]
        linked, held, _, _ = scope_links(members, ids, scope.held)
        days = [day for day in DAYS if any(day in b.schedule.days for b in group)]
        meta = dict(index=index, weekday=", ".join(days) or first.rows[0]["day_of_week"], weekdays=days,
                    term=first.term, through=first.last, date=order(group)[0],
                    start=show(item.start) or first.rows[0]["start_time"].replace("?", "") or "Unknown",
                    end=show(item.end) or "Unknown",
                    schedules={b.cid: b.schedule.describe() for b in group
                               if b.schedule.problem or b.schedule.reason or len(days) > 1},
                    suggestions={cid: scope.suggestions[cid] for cid in ids
                                 if cid in scope.suggestions and cid in held},
                    placed=[cid for cid in ids if cid in scope.placed],
                    names={b.cid: b.rows[0]["class_name"] for b in group},
                    listed_sizes=bundle.staging is not None)
        if first.problem:
            meta["blocked_members"] = {**enrollment_groups(members),
                                       **{cid: linked[cid] for cid in ids if cid in held}}
            meta.update(status="unsupported" if first.kind in ("category", "capacity") else "blocked", problem=first.kind,
                        lesson=first.cid if first.kind in PROGRAM_REVIEW else "",
                        category=first.rows[0]["cat_1"].strip() if first.kind in PROGRAM_MESSAGES else "",
                        held_rosters={cid: dict(ids=linked[cid], reason=held[cid]) for cid in ids if cid in held},
                        classes=len(ids), bookings=len(meta["blocked_members"]),
                        enrolled=len({sid for m in meta["blocked_members"].values() for sid in m}),
                        available=len(pool), messages=[first.problem], exported=False, assigned_groups=0)
            slots.append((None, meta))
        else:
            slot_rows = [row for b in group for row in b.rows]
            slot = PilotSlot(date.fromisoformat(meta["date"]), item.start, slot_rows, members, pool, False,
                             {cid: held[cid] for cid in ids if cid in held})
            slots.append((slot, meta))
    return slots, warnings, scope


def weekdays(slot):
    return slot.get("weekdays") or [slot["weekday"]]


def conflicts(a, b):
    if a["start"] >= b["end"] or b["start"] >= a["end"]:
        return False
    # Overlapping registration windows may share no actual lesson date.
    first = date.fromisoformat(max(a["date"], b["date"]))
    last = date.fromisoformat(min(a["through"], b["through"]))
    return any((DAYS.index(day) - first.weekday()) % 7 <= (last - first).days
               for day in set(weekdays(a)) & set(weekdays(b)))


def check_selection(slots, selected):
    if not selected or any(type(i) is not int or not 0 <= i < len(slots) or
                           slots[i]["status"] in ("unsupported", "blocked") for i in selected):
        raise ValueError("Select supported slots with verified registration periods.")
    retained = {i for i, slot in enumerate(slots) if slot["exported"]}
    for i in selected:
        for j in retained.union(selected) - {i}:
            if conflicts(slots[i], slots[j]):
                raise ValueError(f"Slots {i+1} and {j+1} overlap. Check selected and retained results.")
