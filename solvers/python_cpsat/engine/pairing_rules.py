"""HC-4 measurements shared by the fixed-roster, loader and proposal checks."""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal, Protocol

from .config import PAIRING_CONSTRAINTS


class PairMember(Protocol):
    @property
    def skill_level(self) -> int | None: ...

    @property
    def age(self) -> float | None: ...


@dataclass(frozen=True)
class PairGap:
    field: Literal["skill_level", "age"]
    difference: int | float
    limit: int


def pair_gaps(first: PairMember, second: PairMember, *, allow_missing: bool = False) -> Iterator[PairGap]:
    """Yield gaps over the inclusive limits, in level-then-age order.

    Only partial-roster review can skip dimensions that are still unknown.
    """
    fields: tuple[tuple[Literal["skill_level", "age"], str], ...] = (
        ("skill_level", "max_level_diff"),
        ("age", "max_age_diff"),
    )
    for field, limit_key in fields:
        left, right = getattr(first, field), getattr(second, field)
        if allow_missing and (left is None or right is None):
            continue
        difference = abs(left - right)
        limit = PAIRING_CONSTRAINTS[limit_key]
        if difference > limit:
            yield PairGap(field, difference, limit)
