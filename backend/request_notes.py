"""Jackrabbit notes for staff to read beside a booking.

They stay in memory. No file, result, report or log receives them, and matching never reads them.
"""

import csv
import io

from backend.jackrabbit_bundle import STUDENTS_FILE


def read(bundle) -> dict[str, dict]:
    """Return each swimmer with a note, or whose notes could not be read. A bare number is only a count."""
    found = {}
    for row in csv.DictReader(io.StringIO(bundle.files[STUDENTS_FILE].lstrip("\ufeff"), newline="")):
        text = (row.get("Notes") or "").strip()
        status = row.get("Notes Capture Status") or ("captured" if text else "blank")
        if status == "captured" and text and not text.isdigit():
            found[row["Student ID"].strip()] = dict(text=text)
        elif status not in ("captured", "blank"):
            found[row["Student ID"].strip()] = dict(text="", unread=True)
    return found
