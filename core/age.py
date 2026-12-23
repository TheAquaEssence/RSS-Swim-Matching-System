"""Decide which ages apply across a recurring booking, without inventing a birthday.

Every path reads the same facts: Keep, solving, alternatives, edits, locks and
final validation. Dates are compared on the calendar before any rounding.
"""

import calendar
from dataclasses import dataclass
from datetime import date, timedelta

from core.roster_scope import DAYS, parse_days

BABY_MONTHS = 30
ADULT_YEARS = 18
PAIR_REVIEW_YEARS = 2
OLDEST = 120
AGE_FIELDS = ("dob", "age", "age_precision", "age_reference_date", "age_capture")


def add_months(day, months, *, roll_forward=False):
    """Move by calendar months. A missing day rolls the way the caller needs to stay safe."""
    index = day.year * 12 + day.month - 1 + months
    year, month = divmod(index, 12)
    last = calendar.monthrange(year, month + 1)[1]
    if day.day <= last:
        return date(year, month + 1, day.day)
    end = date(year, month + 1, last)
    return end + timedelta(days=1) if roll_forward else end


def parse_day(value):
    try:
        return date.fromisoformat(str(value or "").strip())
    except ValueError:
        return None


def lesson_span(booking):
    """First and last weekly lesson in the class dates, or nothing if either is unknown."""
    start, end = parse_day(booking.get("start_date")), parse_day(booking.get("end_date"))
    days = parse_days(booking.get("day_of_week"))
    if not start or not end or not days or start > end:
        return None
    firsts = [start + timedelta(days=(DAYS.index(d) - start.weekday()) % 7) for d in days]
    lasts = [end - timedelta(days=(end.weekday() - DAYS.index(d)) % 7) for d in days]
    return (min(firsts), max(lasts)) if min(firsts) <= max(lasts) else None


def years_between(born, day):
    months = (day.year - born.year) * 12 + day.month - born.month - (day.day < born.day)
    return months / 12


def _birthdays(row, months):
    """Earliest and latest birth dates that fit completed months on a known date."""
    reference = parse_day(row.get("age_reference_date"))
    precision = str(row.get("age_precision") or "").strip()
    if not reference or precision not in ("years", "months"):
        return None
    span = 12 if precision == "years" else 1
    return (add_months(reference, -(months + span)) + timedelta(days=1), add_months(reference, -months, roll_forward=True))


@dataclass(frozen=True)
class AgeFacts:
    needs_baby: bool
    needs_adult: bool
    source: str
    low: float | None = None
    high: float | None = None
    born: date | None = None
    concerns: tuple[str, ...] = ()
    shown: float | None = None
    # Two undated ages from one export compare as recorded, before allowing for elapsed time.
    recorded: tuple[float, float] | None = None


def _reported(row):
    """Bounds of the supplied age on the day it was recorded."""
    text = str(row.get("age") or "").strip()
    try:
        value = float(text)
    except ValueError:
        return None
    if not 0 <= value <= OLDEST:
        return None
    precision = str(row.get("age_precision") or "").strip()
    if precision == "years":
        return value, value + 1
    if precision == "months":
        months = round(value * 12)
        return months / 12, (months + 1) / 12
    if precision == "decimal_years":
        step = 10.0 ** -max(1, len(text.partition(".")[2].rstrip("0")))
        return max(0, value - step), value + step
    return value, value


def assess(row, booking=None):
    """Combine every requirement either source supports on any lesson date."""
    span = lesson_span(booking or {})
    reported = _reported(row)
    precision = str(row.get("age_precision") or "").strip()
    born = parse_day(row.get("dob"))
    concerns = []
    if born and (born.year < 1900 or (span and (born > span[0] or years_between(born, span[1]) > OLDEST))):
        born = None
        concerns.append("invalid_dob")
    capture = str(row.get("age_capture") or "").strip()
    value = None if reported is None else round(float(str(row["age"]).strip()), 2)

    # An explicit staff or internal value has no precision marker and is used as entered.
    supplied = None
    if reported:
        low, high = reported
        reference = parse_day(row.get("age_reference_date"))
        if precision and span:
            if reference:
                low += (span[0] - reference).days / 365.25
                high += (span[1] - reference).days / 365.25
            else:
                length = (span[1] - span[0]).days / 365.25
                low, high = low - length, high + length
        supplied = (max(0.0, low), high)

    if born and span:
        baby = span[0] < add_months(born, BABY_MONTHS, roll_forward=True)
        adult = span[1] >= add_months(born, ADULT_YEARS * 12)
        low, high = years_between(born, span[0]), years_between(born, span[1])
        if supplied and precision and capture != "confirmed" and _disagree(born, span, row, reported):
            concerns.append("age_conflict")
            other = _supplied_needs(row, span, supplied, reported)
            baby, adult = baby or other[0], adult or other[1]
        return AgeFacts(baby, adult, "dob", low, high, born, tuple(concerns), round(low, 2))
    if supplied and reported:
        if precision:
            concerns.append("age_fallback")
        elif not born:
            concerns.append("age_entered")
        baby, adult = _supplied_needs(row, span, supplied, reported)
        return AgeFacts(baby, adult, "age", supplied[0], supplied[1], None, tuple(concerns), value,
                        None if parse_day(row.get("age_reference_date")) else reported)
    concerns.append("age_failed" if capture == "failed" else "age_unknown")
    return AgeFacts(True, True, "unknown", concerns=tuple(concerns))


def _supplied_needs(row, span, supplied, reported):
    """Prefer whole calendar months. Otherwise compare the widest plausible range."""
    births = _birthdays(row, round(reported[0] * 12)) if span else None
    if births:
        return (span[0] < add_months(births[1], BABY_MONTHS, roll_forward=True),
                span[1] >= add_months(births[0], ADULT_YEARS * 12))
    # Upper bounds of a range are exclusive, a single entered value is not.
    exact = supplied[0] == supplied[1]
    return (supplied[0] < BABY_MONTHS / 12,
            supplied[1] >= ADULT_YEARS if exact else supplied[1] > ADULT_YEARS + 1e-9)


def _disagree(born, span, row, reported):
    """Allow for elapsed time before calling two sources different."""
    if births := _birthdays(row, round(reported[0] * 12)):
        return not births[0] <= born <= births[1]
    reference = parse_day(row.get("age_reference_date"))
    low, high = reported
    if reference:
        actual = years_between(born, reference)
        return not (low - 1 / 12 < actual < high) if high > low else abs(actual - low) >= 1 / 12
    return high < years_between(born, span[0]) - 1 or low > years_between(born, span[1]) + 1


def correct(row, field, value):
    """Apply a staff correction. It settles any disagreement with the other source."""
    if field == "dob":
        row.update(dob=value, age_capture="confirmed")
    else:
        row.update(age=value, dob="", age_precision="", age_reference_date="", age_capture="")


def pair_gap(first, second):
    """Classify an existing pair: within two years, over it, or unverifiable."""
    if first.born and second.born:
        older, younger = sorted((first.born, second.born))
        return "over" if add_months(older, PAIR_REVIEW_YEARS * 12, roll_forward=True) < younger else ""
    if None in (first.low, first.high, second.low, second.high):
        return "unknown"
    a, b = (first.low, first.high), (second.low, second.high)
    if first.recorded and second.recorded:
        a, b = first.recorded, second.recorded
    widest = max(a[1] - b[0], b[1] - a[0])
    nearest = max(a[0] - b[1], b[0] - a[1], 0)
    if nearest > PAIR_REVIEW_YEARS + 1e-9:
        return "over"
    return "unknown" if widest > PAIR_REVIEW_YEARS + 1e-9 else ""
