"""Validate the release's single-slot boundary without changing group identity."""

import csv
import re
from datetime import datetime

DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_DAY_NAMES = {name: day for day in DAYS for name in (day.casefold(), day[:3].casefold())}
_DAY_NAMES.update(tues="Tuesday", wednes="Wednesday", thur="Thursday", thurs="Thursday")


class InputValidationError(ValueError):
    """A known input fault with an operator-safe correction message."""


def validate_csv_shape(source, description):
    """Reject ambiguous rows before DictReader or pandas can discard ID fields."""
    try:
        rows = csv.reader(source, strict=True)
        headers = next(rows, [])
        names = [name.strip().casefold() for name in headers]
        if len(set(names)) != len(headers) or any(not h or "\0" in h for h in names):
            raise InputValidationError(f"{description} CSV has duplicate or invalid column names")
        for number, row in enumerate(rows, 2):
            if row and (len(row) != len(headers) or any("\0" in cell for cell in row)):
                raise InputValidationError(
                    f"{description} row {number}: check CSV fields against the header"
                )
    except csv.Error as exc:
        raise InputValidationError(f"Failed to parse {description} CSV. Check quoting and field sizes.") from exc


def parse_days(text):
    """Return the listed weekdays in calendar order, or nothing if any part is unclear."""
    parts = [p for p in re.split(r"[\s,;/&|+]+|\band\b", str(text or "").casefold()) if p and p != "and"]
    found = [_DAY_NAMES.get(part.rstrip(".")) for part in parts]
    if None in found or len(set(found)) != len(found):
        return ()
    return tuple(day for day in DAYS if day in found)


def slot_key(row):
    """Validate a class and return its normalized weekday and minute bounds."""
    days = ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday')
    cid = str(row.get('class_id', '')).strip()
    if not cid.isascii() or not cid.isdigit():
        raise InputValidationError("Supply a numeric class_id for every booked group")
    day_text = str(row.get('day_of_week', '')).strip().casefold()
    day = next((d for d in days if day_text in (d.casefold(), d[:3].casefold())), None)
    if day is None:
        raise InputValidationError(f'Class {cid}: supply one valid day of week')
    times = []
    for field in ('start_time', 'end_time'):
        value = str(row.get(field, '')).strip().upper()
        parsed = None
        for pattern in ('%H:%M', '%I:%M %p'):
            try:
                parsed = datetime.strptime(value, pattern)
                break
            except ValueError:
                pass
        if parsed is None:
            raise InputValidationError(f'Class {cid}: missing or invalid {field}')
        times.append(parsed.hour * 60 + parsed.minute)
    if times[1] - times[0] != 30:
        raise InputValidationError(f'Class {cid}: the supported time slot must last 30 minutes')
    return day, times[0], times[1]


def validate_single_slot(rows):
    slots = {slot_key(row) for row in rows}
    if not slots:
        raise InputValidationError("Supply at least one booked class in a single 30-minute slot")
    if len(slots) > 1:
        descriptions = [f'{day} {start // 60:02d}:{start % 60:02d}–{end // 60:02d}:{end % 60:02d}'
                        for day, start, end in sorted(slots)]
        raise InputValidationError(
            'Multiple time slots found: ' + '; '.join(descriptions) +
            '. No matching can run. Select one 30-minute slot.'
        )
