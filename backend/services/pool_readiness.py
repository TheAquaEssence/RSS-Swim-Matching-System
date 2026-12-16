"""Read-only checks for the instructor file selected for this slot."""

import csv
import io
from collections import Counter
from pathlib import Path
from typing import Callable

from backend.instructor_source_schema import STYLE_COLOR_PROFILE_COLUMNS
from backend.services.repository import SqliteRepository
from backend.spreadsheet_import import read_tabular_file_text


_QUALIFICATIONS = ("can_teach_babies", "can_teach_adults", "can_teach_adapted")


def _read_pool(path: Path, *, using_db: bool) -> tuple[Counter[str], bool]:
    if not path.is_file():
        raise ValueError("Missing pool file")
    rows = csv.reader(io.StringIO(read_tabular_file_text(path)), strict=True)
    header = next(rows, [])
    # The compatibility importer also accepts ActiveStaff exports. Database
    # mode always requires the explicit pool's internal instructor_id column.
    key = "instructor_id" if using_db or "instructor_id" in header else "Staff ID"
    if header.count(key) != 1:
        raise ValueError("Expected one instructor ID column")
    index = header.index(key)
    counts = Counter()
    for row in rows:
        if not row:
            continue
        if len(row) != len(header):
            raise ValueError("Malformed pool row")
        instructor_id = row[index].strip()
        if not instructor_id or not instructor_id.isprintable():
            raise ValueError("Missing or invalid instructor ID")
        counts[instructor_id] += 1
    if not counts:
        raise ValueError("Empty pool")
    profile_columns = {"first_name", "last_name", *STYLE_COLOR_PROFILE_COLUMNS, *_QUALIFICATIONS}
    return counts, key == "Staff ID" or profile_columns.issubset(header)


def _complete(profile: dict, references: dict) -> bool:
    # The editor's profile_source flag alone covers only the four traits.
    return (
        profile.get("profile_source") == 0
        and profile.get("used_default_profile") == 0
        and all((profile.get(field) or "").strip() for field in ("first_name", "last_name"))
        and all(
            profile.get(f"{position}_{trait}_id") in references[f"{trait}_names"]
            for position in ("primary", "secondary")
            for trait in ("color", "style")
        )
        and all(profile.get(field) in (0, 1) for field in _QUALIFICATIONS)
    )


def pool_readiness(
    *,
    selected: str,
    using_db: bool,
    demo_paths: tuple[str, ...],
    resolve: Callable[[str], Path],
    repository: SqliteRepository,
    load_references: Callable[[], dict],
) -> dict:
    result = {
        "ok": True,
        "mode": "database" if using_db else "csv",
        "selected_ids": [],
        "complete_ids": [],
        "missing_ids": [],
        "incomplete_ids": [],
        "duplicate_ids": [],
    }
    if not selected:
        return dict(result, status="no_pool")
    try:
        path = resolve(selected).resolve()
        if any(path == resolve(demo).resolve() for demo in demo_paths if demo):
            return dict(result, status="demo_pool")
        counts, has_profiles = _read_pool(path, using_db=using_db)
    except Exception:
        # File, CSV and workbook errors can include paths or row contents.
        return dict(result, status="invalid_pool")

    result["selected_ids"] = list(counts)
    duplicates = [key for key, count in counts.items() if count > 1]
    if duplicates:
        return dict(result, status="duplicate_ids", duplicate_ids=duplicates)
    if not using_db:
        return dict(result, status="csv" if has_profiles else "csv_needs_profiles")

    try:
        # SQLite's normal connection would create a missing database on read.
        if not repository.db_path.is_file():
            return dict(result, status="database_unavailable")
        profiles = {row["instructor_id"]: row for row in repository.list_instructors()}
    except Exception:
        return dict(result, status="database_unavailable")
    if not profiles:
        return dict(result, status="empty_database", missing_ids=list(counts))

    references = load_references()
    if not references["color_names"] or not references["style_names"]:
        return dict(result, status="references_unavailable")
    for instructor_id in counts:
        profile = profiles.get(instructor_id)
        if profile is None:
            result["missing_ids"].append(instructor_id)
        elif _complete(profile, references):
            result["complete_ids"].append(instructor_id)
        else:
            result["incomplete_ids"].append(instructor_id)
    needs_completion = result["missing_ids"] or result["incomplete_ids"]
    return dict(result, status="needs_completion" if needs_completion else "complete")
