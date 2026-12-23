"""Build an immutable job input from the slot's selected instructor IDs.

The selected file alone decides who is in the pool. Saved profiles only add
evidence about those instructors, one field at a time.
"""

import csv
import io
from pathlib import Path

from backend.csv_import import INSTRUCTORS_INTERNAL_HEADERS, import_instructors
from backend.spreadsheet_import import read_tabular_file_text
from core.instructor_profile import NAMES, PROFILE_FIELDS, QUALIFICATIONS, clean
from core.roster_scope import validate_csv_shape


class DuplicateInstructorID(ValueError):
    def __init__(self, iid: str, number: int):
        super().__init__(f"The instructor pool contains duplicate instructor_id on row {number}")
        self.instructor_id = iid


def _rows(text: str, key: str) -> dict[str, dict]:
    if "\x00" in text:
        raise ValueError("Invalid character in instructor CSV")
    reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
    headers = reader.fieldnames or []
    if key not in headers or len(set(headers)) != len(headers):
        raise ValueError(f"The instructor pool requires unique columns including {key}")
    rows = {}
    for row in reader:
        if None in row or None in row.values():
            raise ValueError(f"Instructor pool row {reader.line_num} has the wrong number of fields")
        iid = row[key].strip()
        if not iid:
            raise ValueError(f"The instructor pool has a missing {key} on row {reader.line_num}")
        if iid in rows:
            raise DuplicateInstructorID(iid, reader.line_num)
        row[key] = iid
        rows[iid] = row
    return rows


def read_instructor_pool(source: Path, warnings: list[str]) -> dict[str, dict]:
    """Parse the same selected file for the readiness panel and generation."""
    try:
        text = read_tabular_file_text(source)
    except Exception as exc:
        raise ValueError("Could not read the selected instructor pool. Select a readable CSV or workbook.") from exc
    try:
        validate_csv_shape(io.StringIO(text, newline=""), "Instructor pool")
        headers = next(csv.reader(io.StringIO(text)), [])
        if "Staff ID" in headers:
            if "instructor_id" in headers:
                raise ValueError("Choose one instructor ID column for this pool")
            text, messages = import_instructors(text)
            warnings.extend(messages)
        selected = _rows(text, "instructor_id")
    except csv.Error as exc:
        raise ValueError("Check the instructor pool CSV format") from exc

    for iid in selected:
        if not iid.isascii() or not iid.isdigit():
            raise ValueError("The instructor pool requires numeric instructor_id strings")
    return selected


def available_for_slot(identity: dict) -> bool:
    return identity.get("available_for_slot", "1") == "1"


def merge_profile(incoming: dict, saved: dict | None, trait_ids=None, resolved: dict | None = None):
    """Fill blanks by field and return the profile, the filled fields and the conflicts.

    A disputed permission stays restrictive and other disputed fields keep the
    saved value until staff choose one. Saved profiles are never written here.
    """
    offered, stored = clean(incoming, trait_ids), clean(saved or {}, trait_ids)
    profile, filled, conflicts = {}, {}, []
    for field in (*NAMES, *PROFILE_FIELDS):
        old, new = stored[field], offered[field]
        profile[field] = old or new
        if new and not old and saved is not None:
            filled[field] = new
        # Names differing only in case or spacing agree.
        if not old or not new or " ".join(old.casefold().split()) == " ".join(new.casefold().split()):
            continue
        choice = (resolved or {}).get(field, "")
        if choice:
            profile[field] = new if choice == "incoming" else old
        elif field in QUALIFICATIONS:
            profile[field] = "0"
        conflicts.append(dict(field=field, stored=old, incoming=new, applied=profile[field], choice=choice))
    return profile, filled, conflicts


def prepare_instructor_pool(
    source: Path,
    destination: Path,
    warnings: list[str],
    saved_profiles: str | None,
    trait_ids: dict | None = None,
    resolved: dict | None = None,
) -> list[dict]:
    """Write one profile per available instructor and return what staff should review."""
    selected = read_instructor_pool(source, warnings)
    if not selected:
        warnings.append("The instructor pool is empty. Select available instructors for this slot.")
    elif saved_profiles is None and "primary_color_id" not in next(iter(selected.values())):
        warnings.append("Enable saved profiles to match an ID list, or select a complete instructor CSV.")
    saved = {}
    if saved_profiles is not None:
        try:
            saved = _rows(saved_profiles, "instructor_id") if saved_profiles else {}
        except (ValueError, csv.Error) as exc:
            raise ValueError("Could not load saved profiles for the selected pool. Check the database.") from exc
        if not saved:
            warnings.append("The instructor database is empty. Import and complete the selected profiles.")

    review = []
    with destination.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=INSTRUCTORS_INTERNAL_HEADERS, extrasaction="ignore")
        writer.writeheader()
        for iid, identity in selected.items():
            # A class can introduce an identity for review without selecting it.
            if not available_for_slot(identity):
                warnings.append(f"Instructor {iid} is not in the available pool for this slot.")
                continue
            row = saved.get(iid)
            profile, filled, conflicts = merge_profile(identity, row, trait_ids, (resolved or {}).get(iid))
            missing = [field for field, value in profile.items() if not value]
            if saved_profiles is not None and row is None and set(PROFILE_FIELDS) <= set(missing):
                warnings.append(f"No saved profile for instructor {iid}. Import and complete their profile.")
            if missing or filled or conflicts:
                review.append(dict(instructor_id=iid, missing=missing, filled=filled, conflicts=conflicts,
                                   name=" ".join(filter(None, (profile[n] for n in NAMES)))))
            known = {**identity, **(row or {})}
            # The report reader expects these optional columns. Missing
            # certification must never become a positive assertion.
            writer.writerow({"instructor_id": iid, **profile, "used_default_profile": 0, "profile_source": 0,
                             "is_team_captain": known.get("is_team_captain") or "0",
                             "can_teach_NL": known.get("can_teach_NL") or "0"})
    disputed = sum(any(not c["choice"] for c in item["conflicts"]) for item in review)
    if disputed:
        warnings.append(f"{disputed} instructor profile{'s differ' if disputed > 1 else ' differs'} from the pool file. "
                        "Disputed teaching permissions stay off until staff choose a value.")
    return review
