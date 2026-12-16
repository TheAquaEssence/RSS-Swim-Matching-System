"""Validate the release's single-slot boundary without changing group identity."""

from datetime import datetime


def validate_single_slot(rows):
    slots = set()
    days = ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday')
    for row in rows:
        cid = str(row.get('class_id', '')).strip()
        day_text = str(row.get('day_of_week', '')).strip().casefold()
        day = next((d for d in days if day_text in (d.casefold(), d[:3].casefold())), None)
        if day is None:
            raise ValueError(f'Class {cid}: supply one valid day of week')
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
                raise ValueError(f'Class {cid}: missing or invalid {field}')
            times.append(parsed.hour * 60 + parsed.minute)
        if times[1] - times[0] != 30:
            raise ValueError(f'Class {cid}: the supported time slot must last 30 minutes')
        slots.add((day, *times))
    if len(slots) > 1:
        descriptions = [f'{day} {start // 60:02d}:{start % 60:02d}–{end // 60:02d}:{end % 60:02d}'
                        for day, start, end in sorted(slots)]
        raise ValueError('Multiple time slots found: ' + '; '.join(descriptions) +
                         '. No matching can run. Select one 30-minute slot.')
