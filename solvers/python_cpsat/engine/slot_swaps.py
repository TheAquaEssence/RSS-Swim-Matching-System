"""Show how staff could cover an open booking by moving a protected instructor. Nothing here changes the result."""

import numpy as np

from .slot_flow import FlowSolver, Slot


def possible_swaps(scores, sizes, plan, chosen):
    """Find the smallest swap for each open booking that a protected instructor could teach.

    Everyone now assigned stays assigned and every other protected instructor stays put.
    ``None`` means no such swap covers the booking.
    """
    assigned = dict(chosen)
    protected = {iid: cid for cid, iid in chosen if (cid, iid) in plan.ranks}
    staff = sorted({iid for _, iid in scores})
    opened = {cid: [iid for iid in staff if iid in protected and (cid, iid) in scores]
              for cid in sorted(sizes.keys() - assigned.keys())}
    opened = {cid: options for cid, options in opened.items() if options}
    if not opened:
        return {}
    bookings = sorted(sizes)
    row = {cid: n for n, cid in enumerate(bookings)}
    column = {iid: n for n, iid in enumerate(staff)}
    allowed = np.zeros((len(bookings), len(staff)), dtype=bool)
    # Move as few bookings as possible, then prefer a backup, then the better score.
    keep = np.zeros(allowed.shape, dtype=np.int64)
    weights = np.zeros(allowed.shape, dtype=np.int64)
    for edge, (score, _) in scores.items():
        at = row[edge[0]], column[edge[1]]
        allowed[at] = True
        keep[at] = edge in chosen
        weights[at] = keep[at] * 10**9 + plan.backups.get(edge, (0,))[0] * 10**5 + (score or 0)
    flow = FlowSolver()

    def swap(cid, iid):
        base = Slot.of(allowed)
        staffed = np.array([c in assigned or c == cid for c in bookings])
        slot = base.select(staffed, ~staffed).force(row[cid], column[iid])
        for held, booking in protected.items():
            if held != iid:
                slot = slot.force(row[booking], column[held])
        match = flow.solve(slot, weights)
        if match is None:
            return None
        moves = {c: staff[n] for c, n in zip(bookings, match) if n >= 0 and c != cid and assigned[c] != staff[n]}
        source = protected[iid]
        return dict(instructor_id=iid, class_id=source, swimmers=sorted(plan.members[source, iid]),
                    replacement_id=moves[source], moves=moves, gain=sizes[cid])

    result = {}
    for cid, options in opened.items():
        found = [s for iid in options if (s := swap(cid, iid))]
        result[cid] = min(found, key=lambda s: (
            len(s["moves"]), plan.ranks[s["class_id"], s["instructor_id"]], s["instructor_id"]), default=None)
    return result


def swap_message(swap):
    if swap is None:
        return "No swap covers this booking without leaving another one open."
    others = len(swap["moves"]) - 1
    return (f"Possible swap: use instructor {swap['instructor_id']} here and move booking {swap['class_id']} "
            f"to instructor {swap['replacement_id']}"
            + (f", changing {others} more booking{'s' * (others > 1)}" if others else "")
            + f". Swimmers gained: {swap['gain']}.")
