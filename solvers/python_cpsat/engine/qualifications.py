"""Teaching qualification rules for normalized profiles."""

from typing import Literal

from .config import AGE_THRESHOLDS


Qualification = Literal["adapted", "baby", "adult", "blocked"]

PERMISSIONS = {"adapted": "can_teach_adapted", "baby": "can_teach_babies", "adult": "can_teach_adults"}


def age_requirements(age: float | None) -> tuple[bool, bool]:
    """Return baby and adult needs for one exact age. An unknown age needs both."""
    if age is None:
        return True, True
    return age < AGE_THRESHOLDS["baby_max"], age >= AGE_THRESHOLDS["adult_min"]


def qualification_gaps(
    *,
    age: float | None = None,
    age_needs: tuple[bool, bool] | None = None,
    has_special_needs: bool | None,
    can_teach_babies: bool | None,
    can_teach_adults: bool | None,
    can_teach_adapted: bool | None,
) -> tuple[Qualification, ...]:
    """Return gaps. An unknown permission never satisfies a requirement.

    Age needs assessed over a whole series take precedence over one exact age.
    """
    needs_baby, needs_adult = age_needs or age_requirements(age)
    gaps: list[Qualification] = []
    if has_special_needs and not can_teach_adapted:
        gaps.append("adapted")
    if needs_baby and not can_teach_babies:
        gaps.append("baby")
    if needs_adult and not can_teach_adults:
        gaps.append("adult")
    return tuple(gaps)
