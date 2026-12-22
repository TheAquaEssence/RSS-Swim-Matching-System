"""Minimum-cost flow on one fixed slot.

Each booking sends one unit to an eligible instructor or, when allowed, to the
unassigned arc. Each instructor passes on at most one unit. ``Slot`` describes
the assignments still allowed. Solving a linear goal and calling ``optimal``
narrows it to exactly the assignments attaining that optimum, so a later goal
can never trade away an earlier one and no combined weights are needed.

Weights are integers and are maximized.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace

import numpy as np
from ortools.graph.python import min_cost_flow

OPEN = -1
FAR = 1 << 60
UNREACHABLE = FAR >> 1


@dataclass(frozen=True)
class Slot:
    allowed: np.ndarray  # booking by instructor
    required: np.ndarray  # bookings that must be staffed
    staffed: np.ndarray  # instructors that must teach

    @classmethod
    def of(cls, allowed: np.ndarray) -> Slot:
        rows, columns = allowed.shape
        return cls(allowed, np.zeros(rows, bool), np.zeros(columns, bool))

    def only(self, mask: np.ndarray) -> Slot:
        return replace(self, allowed=self.allowed & mask)

    def select(self, bookings: np.ndarray, dropped: np.ndarray) -> Slot:
        """Staff every booking in ``bookings`` and none in ``dropped``."""
        return replace(
            self, allowed=self.allowed & ~dropped[:, None], required=self.required | bookings
        )

    def force(self, booking: int, instructor: int) -> Slot:
        allowed = self.allowed.copy()
        keep = allowed[booking, instructor]
        allowed[booking] = False
        allowed[:, instructor] = False
        allowed[booking, instructor] = keep
        required = self.required.copy()
        required[booking] = True
        return replace(self, allowed=allowed, required=required)

    def forbid(self, booking: int, instructor: int) -> Slot:
        allowed = self.allowed.copy()
        allowed[booking, instructor] = False
        return replace(self, allowed=allowed)

    def intersect(self, other: Slot) -> Slot:
        return Slot(
            self.allowed & other.allowed,
            self.required | other.required,
            self.staffed | other.staffed,
        )


def value(match: np.ndarray, weights: np.ndarray) -> int:
    rows = np.flatnonzero(match != OPEN)
    return int(weights[rows, match[rows]].sum())


class FlowSolver:
    """Solve and inspect slots. ``check`` runs before every solve and may raise."""

    def __init__(self, check: Callable[[], None] = lambda: None):
        self.check = check
        self.solves = 0

    def solve(self, slot: Slot, weights: np.ndarray) -> np.ndarray | None:
        """Return the instructor index per booking, or None if infeasible."""
        self.check()
        self.solves += 1
        rows, columns = slot.allowed.shape
        sink = rows + columns
        booking, staff = np.nonzero(slot.allowed)
        optional = np.flatnonzero(~slot.required)
        free = np.flatnonzero(~slot.staffed)
        tails = np.concatenate([booking, optional, rows + free])
        heads = np.concatenate(
            [rows + staff, np.full(len(optional) + len(free), sink, dtype=np.int64)]
        )
        costs = np.zeros(len(tails), dtype=np.int64)
        costs[: len(booking)] = -weights[booking, staff]
        supplies = np.zeros(sink + 1, dtype=np.int64)
        supplies[:rows] = 1
        supplies[rows:sink] = -slot.staffed.astype(np.int64)
        supplies[sink] = int(slot.staffed.sum()) - rows
        if supplies[sink] > 0:
            return None
        network = min_cost_flow.SimpleMinCostFlow()
        network.add_arcs_with_capacity_and_unit_cost(
            tails.astype(np.int32), heads.astype(np.int32), np.ones(len(tails), dtype=np.int64), costs
        )
        network.set_nodes_supplies(np.arange(sink + 1, dtype=np.int32), supplies)
        status = network.solve()
        if status == network.INFEASIBLE:
            return None
        if status != network.OPTIMAL:
            raise RuntimeError(f"Minimum-cost flow failed with {status.name}")
        match = np.full(rows, OPEN, dtype=np.int64)
        used = np.flatnonzero(network.flows(np.arange(len(booking), dtype=np.int32)))
        match[booking[used]] = staff[used]
        return match

    def optimal(self, slot: Slot, weights: np.ndarray, match: np.ndarray) -> Slot:
        """Narrow ``slot`` to all assignments worth as much as optimal ``match``.

        Complementary slackness against one optimal set of node prices holds for
        every optimum and no other assignment. Prices are residual shortest
        distances. Failing to settle means a negative cycle, so this also checks
        the optimality of ``match`` without relying on the flow library.
        """
        rows, columns = slot.allowed.shape
        used, idle, open_, taken = _state(slot, match)
        cost = np.where(slot.allowed, -weights, FAR)
        price_b = np.zeros(rows, dtype=np.int64)
        price_i = np.zeros(columns, dtype=np.int64)
        price_s = 0
        for _ in range(rows + columns + 2):
            next_i = np.minimum(price_i, (price_b[:, None] + cost).min(axis=0, initial=FAR))
            next_s = min(
                price_s,
                int(price_b[~slot.required].min(initial=FAR)),
                int(next_i[idle].min(initial=FAR)),
            )
            next_i[used] = np.minimum(next_i[used], next_s)
            next_b = price_b.copy()
            next_b[open_] = np.minimum(next_b[open_], next_s)
            next_b[taken] = np.minimum(
                next_b[taken], next_i[match[taken]] + weights[taken, match[taken]]
            )
            settled = (
                next_s == price_s
                and np.array_equal(next_i, price_i)
                and np.array_equal(next_b, price_b)
            )
            price_b, price_i, price_s = next_b, next_i, next_s
            if settled:
                break
        else:
            raise RuntimeError("Minimum-cost flow result is not optimal")
        tight = price_b[:, None] - weights == price_i[None, :]
        # A positive price gap closes an arc. A negative one saturates it.
        unused = ~slot.staffed & (price_i > price_s)
        return Slot(
            slot.allowed & tight & ~unused[None, :],
            slot.required | (price_b > price_s),
            slot.staffed | (price_i < price_s),
        )

    def forced(self, slot: Slot, weights: np.ndarray, match: np.ndarray, booking: int):
        """Best total with ``booking`` given to each instructor, from optimal ``match``.

        Returns totals and a mask of the instructors that are possible at all.
        """
        self.check()
        rows, columns = slot.allowed.shape
        used, idle, open_, taken = _state(slot, match)
        cost = np.where(slot.allowed, -weights, FAR)
        to_b = np.full(rows, FAR, dtype=np.int64)
        to_b[booking] = 0
        to_i = np.full(columns, FAR, dtype=np.int64)
        to_s = FAR
        for _ in range(rows + columns + 2):
            next_i = to_i.copy()
            next_i[match[taken]] = np.minimum(
                next_i[match[taken]], _add(to_b[taken], weights[taken, match[taken]])
            )
            next_i[idle] = np.minimum(next_i[idle], to_s)
            next_s = min(
                to_s, int(to_b[open_].min(initial=FAR)), int(next_i[used].min(initial=FAR))
            )
            next_b = np.minimum(to_b, _add(cost, next_i[None, :]).min(axis=1, initial=FAR))
            next_b[~slot.required] = np.minimum(next_b[~slot.required], next_s)
            next_b[booking] = 0
            settled = (
                next_s == to_s and np.array_equal(next_i, to_i) and np.array_equal(next_b, to_b)
            )
            to_b, to_i, to_s = next_b, next_i, next_s
            if settled:
                break
        else:
            raise RuntimeError("Minimum-cost flow result is not optimal")
        possible = slot.allowed[booking] & (to_i < UNREACHABLE)
        totals = value(match, weights) + weights[booking] - np.where(possible, to_i, 0)
        return totals, possible

    def varying(self, slot: Slot, match: np.ndarray) -> np.ndarray:
        """Bookings staffed in some allowed assignments and open in others."""
        used, idle, open_, taken = _state(slot, match)
        rows, columns = slot.allowed.shape
        # Instructors reachable from the unassigned node, along residual arcs.
        from_b, from_i = open_.copy(), used.copy()
        while True:
            next_i = from_i | (slot.allowed & from_b[:, None]).any(axis=0)
            next_b = from_b.copy()
            next_b[taken] |= next_i[match[taken]]
            if np.array_equal(next_i, from_i) and np.array_equal(next_b, from_b):
                break
            from_b, from_i = next_b, next_i
        # Instructors that can reach the unassigned node.
        to_i = idle.copy()
        while True:
            next_b = (~slot.required) | (slot.allowed & to_i[None, :]).any(axis=1)
            next_i = to_i.copy()
            next_i[match[taken]] |= next_b[taken]
            if np.array_equal(next_i, to_i):
                break
            to_i = next_i
        result = np.zeros(rows, bool)
        result[taken] = ~slot.required[taken] & from_i[match[taken]]
        # An open booking enters through any instructor, ignoring its own open arc.
        result[open_] = (slot.allowed[open_] & to_i[None, :]).any(axis=1)
        return result

    def best_with_most(self, slot, total, preferred, bound, incumbent):
        """Maximize preferred assignments, then ``total``, keeping ``total >= bound``.

        The bound couples the whole slot, so a single flow can leave a gap.
        Combined flow objectives give an exact upper limit for each branch.
        Exchanges between the two limiting assignments normally reach it. If
        not, branch on one preferred assignment. The result is always proven.
        """
        counts = preferred.astype(np.int64)
        large = int(np.where(slot.allowed, np.abs(total), 0).max(axis=1, initial=0).sum()) * 2 + 1

        def key(match):
            return value(match, counts), value(match, total)

        best = incumbent
        best_key = key(incumbent)

        def offer(match):
            nonlocal best, best_key
            candidate = key(match)
            if candidate[1] >= bound and candidate > best_key:
                best, best_key = match, candidate

        branches = [slot]
        while branches:
            branch = branches.pop()
            low = self.solve(branch, total)
            if low is None or value(low, total) < bound:
                continue
            offer(low)
            high = self.solve(branch, counts * large + total)
            if value(high, total) >= bound:
                offer(high)
                continue
            while True:
                (low_count, low_total), (high_count, high_total) = key(low), key(high)
                gain, loss = high_count - low_count, low_total - high_total
                mixed = gain * total + loss * counts
                middle = self.solve(branch, mixed)
                if value(middle, mixed) == value(low, mixed):
                    break
                if value(middle, total) >= bound:
                    low = middle
                else:
                    high = middle
            offer(low)
            limit = low_count + (low_total - bound) * gain // loss
            ceiling = low_total - -(-(limit - low_count) * loss // gain)
            if (limit, ceiling) <= best_key:
                continue
            offer(_exchange(low, high, counts, limit - low_count))
            if (limit, ceiling) <= best_key:
                continue
            row = next(
                b for b in np.flatnonzero(low != high) if high[b] != OPEN and counts[b, high[b]]
            )
            branches.append(branch.forbid(row, high[row]))
            branches.append(branch.force(row, high[row]))
        return best


def _add(left, right):
    return np.minimum(left + right, FAR)


def _state(slot, match):
    taken = np.flatnonzero(match != OPEN)
    busy = np.zeros(slot.allowed.shape[1], bool)
    busy[match[taken]] = True
    return busy & ~slot.staffed, ~busy & ~slot.staffed, match == OPEN, taken


def _exchange(low, high, counts, target):
    """Apply independent exchanges from ``low`` towards ``high``.

    Reach the largest preferred gain up to ``target``. Every exchange keeps
    fixed bookings and required instructors covered.
    """
    owner: dict[tuple[str, int], int] = {}
    group: dict[int, int] = {}

    def find(b):
        while group[b] != b:
            b = group[b]
        return b

    for b in map(int, np.flatnonzero(low != high)):
        group[b] = b
        for instructor in (int(low[b]), int(high[b])):
            if instructor != OPEN:
                other = owner.setdefault(("staff", instructor), b)
                group[find(b)] = find(other)
    exchanges: dict[int, list[int]] = {}
    for b in group:
        exchanges.setdefault(find(b), []).append(b)
    reachable: dict[int, list[int]] = {0: []}
    for members in exchanges.values():
        rows = np.array(members)
        gain = value(high[rows], counts[rows]) - value(low[rows], counts[rows])
        for reached, chosen in list(reachable.items()):
            reachable.setdefault(reached + gain, chosen + members)
    result = low.copy()
    rows = np.array(reachable[max(g for g in reachable if g <= target)], dtype=np.int64)
    result[rows] = high[rows]
    return result
