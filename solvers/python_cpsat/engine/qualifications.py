"""Teaching qualification rules for normalized profiles."""

from typing import Literal

from .config import AGE_THRESHOLDS


Qualification = Literal["adapted", "baby", "adult"]


def qualification_gaps(
    *,
    age: float | None,
    has_special_needs: bool | None,
    can_teach_babies: bool | None,
    can_teach_adults: bool | None,
    can_teach_adapted: bool | None,
) -> tuple[Qualification, ...]:
    """Return confirmed gaps. Callers validate and report incomplete inputs."""
    gaps: list[Qualification] = []
    if has_special_needs and can_teach_adapted is not None and not can_teach_adapted:
        gaps.append("adapted")
    if age is not None:
        if age < AGE_THRESHOLDS["baby_max"] and can_teach_babies is not None and not can_teach_babies:
            gaps.append("baby")
        if age >= AGE_THRESHOLDS["adult_min"] and can_teach_adults is not None and not can_teach_adults:
            gaps.append("adult")
    return tuple(gaps)
