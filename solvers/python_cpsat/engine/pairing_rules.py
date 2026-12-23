"""HC-4 pair limit shared by the fixed-roster, loader and proposal checks.

Only the RSS level can hold an existing pair. An age gap over two years is an
authorized exception that staff review. See core/age.py.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Protocol

from .config import PAIRING_CONSTRAINTS


class PairMember(Protocol):
    @property
    def skill_level(self) -> int | None: ...


@dataclass(frozen=True)
class PairGap:
    difference: int
    limit: int


def pair_gaps(first: PairMember, second: PairMember, *, allow_missing: bool = False) -> Iterator[PairGap]:
    """Yield an RSS gap over the inclusive limit. Only partial review can skip unknown levels."""
    left, right = first.skill_level, second.skill_level
    if left is None or right is None:
        if allow_missing:
            return
        raise ValueError("Pair levels must be known before matching")
    difference = abs(left - right)
    limit = PAIRING_CONSTRAINTS["max_level_diff"]
    if difference > limit:
        yield PairGap(difference, limit)
