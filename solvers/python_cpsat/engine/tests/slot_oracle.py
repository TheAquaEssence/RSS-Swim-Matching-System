"""Exhaustive check of the fixed-slot priority order.

This enumerates every legal assignment of a small slot and filters the list one
rule at a time. It shares no optimization, ranking or scoring code with either
production optimizer.
"""

from hashlib import sha256
from itertools import combinations


def _points(value):
    return round(value * 100)


def _legal(members, coach):
    for s in members:
        if s.has_special_needs and not coach.can_teach_adapted:
            return False
        if s.age < 2.5 and not coach.can_teach_babies:
            return False
        if s.age >= 18 and not coach.can_teach_adults:
            return False
    return True


def _enumerate(options):
    results = [{}]
    for cid, coaches in options.items():
        results = [
            {**taken, **({cid: iid} if iid else {})}
            for taken in results
            for iid in [None, *coaches]
            if iid is None or iid not in taken.values()
        ]
    return results


def _claims(case, options):
    history = {h.swimmer_id: h for h in case.history}
    claims = {}
    for cid, members in case.groups.items():
        for s in members:
            record = history.get(s.swimmer_id)
            if record and record.instructor_id in options[cid]:
                counts = case.evidence[s.swimmer_id]["counts"]
                claims.setdefault((cid, record.instructor_id), []).append(counts)
    return claims


def _ranked(edges, claims, private):
    """Rank a group of claims on the best unit shared by all of them, or None."""
    for unit in ("actual", "scheduled", "reported"):
        if all(unit in counts for e in edges for counts in claims[e]):
            return {e: (max(c[unit] for c in claims[e]), e[0] in private) for e in edges}
    return None


def _histogram(outcome, ranks, levels):
    kept = [ranks[e] for e in outcome.items() if e in ranks]
    return [kept.count(level) for level in levels]


def _best_histogram(outcomes, ranks):
    levels = sorted(set(ranks.values()), reverse=True)
    best = max(_histogram(o, ranks, levels) for o in outcomes)
    return [o for o in outcomes if _histogram(o, ranks, levels) == best]


def _merge(groups):
    groups = [set(g) for g in groups]
    merged = []
    for g in groups:
        touching = [m for m in merged if m & g]
        merged = [m for m in merged if not m & g] + [g.union(*touching)]
    return merged


def _claim_ranks(covered, claims, private):
    # Claims sharing a booking or instructor are compared directly.
    groups = _merge([{e} | {o for o in claims if o[0] == e[0] or o[1] == e[1]} for e in claims])
    units = {}
    ranked = {}

    def rank(group):
        ranks = _ranked(group, claims, private)
        if ranks:
            ranked[frozenset(group)] = ranks
            units[frozenset(group)] = next(
                u for u in ("actual", "scheduled", "reported")
                if all(u in c for e in group for c in claims[e]))

    for group in groups:
        rank(group)
    while len(set(units.values())) > 1:
        best = {g: {id(o) for o in _best_histogram(covered, r)} for g, r in ranked.items()}
        minimal = []
        for size in range(2, len(best) + 1):
            for chosen in combinations(sorted(best, key=sorted), size):
                if any(m <= set(chosen) for m in minimal):
                    continue
                if not set.intersection(*(best[g] for g in chosen)):
                    minimal.append(set(chosen))
        if not minimal:
            break
        for conflict in _merge(minimal):
            for g in conflict:
                del ranked[g], units[g]
            rank(set().union(*conflict))
    return {e: r for ranks in ranked.values() for e, r in ranks.items()}


def optimal_assignments(case):
    """Return every assignment that satisfies the full order, plus its measures."""
    groups = case.groups
    options = {cid: [c.instructor_id for c in case.staff if _legal(members, c)]
               for cid, members in groups.items()}
    outcomes = _enumerate(options)

    def coverage(o):
        return sum(len(groups[cid]) for cid in o)

    most = max(map(coverage, outcomes))
    covered = outcomes = [o for o in outcomes if coverage(o) == most]

    private = {row.class_id for row, *_ in case.singles if row.booking_type == "private"}
    ranks = _claim_ranks(covered, _claims(case, options), private)
    if ranks:
        outcomes = _best_histogram(outcomes, ranks)

    tied = {cid for cid in groups if len({cid in o for o in outcomes}) == 2}
    terms = {row.session for row, *_ in [*case.singles, *case.pairs]}
    term = terms.pop() if len(terms) == 1 else ""
    for cid in sorted(tied, key=lambda c: sha256(f"{term}\0{c}".encode()).hexdigest()):
        outcomes = [o for o in outcomes if cid in o] or outcomes

    known = {cid: [s.swimmer_id for s in members if s.swimmer_type_id == "1"]
             for cid, members in groups.items()}

    traits = {c.instructor_id: None not in (c.primary_color_id, c.secondary_color_id,
                                            c.primary_style_id, c.secondary_style_id) for c in case.staff}

    def rounded_mean(values):
        return (2 * sum(values) + len(values)) // (2 * len(values)) if values else None

    def compared(measure, cid, iid):
        """Without traits an instructor stands at the average of the booking's scored staff."""
        if traits[iid]:
            return measure(cid, iid)
        return rounded_mean([measure(cid, i) for i in options[cid] if traits[i]])

    def booking(cid, iid):
        values = [case.scores[sid, iid] for sid in known[cid]]
        if len(values) == 2:
            return _points(round(2 * values[0] * values[1] / sum(values), 2)) if sum(values) else 0
        return _points(values[0]) if values else None

    kept = [_points(k["compatibility_score"]) for k in case.kept if k["compatibility_score"] is not None]

    def lowest(cid, iid):
        return min(_points(case.scores[sid, iid]) for sid in known[cid])

    # A booking counts once any instructor who can teach it has a score.
    known = {cid: ids if any(traits[i] for i in options[cid]) else [] for cid, ids in known.items()}

    def total(o):
        return sum(kept) + sum(compared(booking, c, i) * len(known[c]) for c, i in o.items() if known[c])

    def weakest(o):
        return min(kept + [compared(lowest, c, i) for c, i in o.items() if known[c]])

    measures = dict(coverage=most, tied=tied, ranks=ranks)
    if any(known[cid] for cid in outcomes[0]):
        assessed = len(kept) + sum(len(known[cid]) for cid in outcomes[0])
        maximum = max(map(total, outcomes))
        outcomes = [o for o in outcomes if maximum - total(o) <= 200 * assessed]
        floor = max(map(weakest, outcomes))
        outcomes = [o for o in outcomes if weakest(o) == floor]
        preferred = set()
        for cid, members in groups.items():
            if cid not in outcomes[0] or not known[cid]:
                continue
            measured = [booking(cid, o[cid]) for o in outcomes if traits[o[cid]]]
            if not measured:
                continue
            top = max(measured)
            for s in members:
                for iid in case.evidence.get(s.swimmer_id, {}).get("familiar", ()):
                    if ((cid, iid) not in ranks and iid in options[cid] and traits[iid]
                            and 0 <= top - booking(cid, iid) <= 500):
                        preferred.add((cid, iid))
        most = max(len(preferred & o.items()) for o in outcomes)
        outcomes = [o for o in outcomes if len(preferred & o.items()) == most]
        best = max(map(total, outcomes))
        outcomes = [o for o in outcomes if total(o) == best]
        measures.update(assessed=assessed, maximum=maximum, minimum=floor, familiar=most, total=best)
    return outcomes, measures
