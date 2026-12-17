"""Read-only checks for the instructor file selected for this slot."""

from pathlib import Path
from typing import Callable

from backend.instructor_source_schema import STYLE_COLOR_PROFILE_COLUMNS
from backend.services.repository import SqliteRepository
from backend.services.instructor_pool import (
    DuplicateInstructorID, available_for_slot, read_instructor_pool,
)
from backend.services.source_readiness import synthetic_source
from solvers.python_cpsat.engine.partial_roster import missing_instructor_fields


_QUALIFICATIONS = ("can_teach_babies", "can_teach_adults", "can_teach_adapted")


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
        "missing_fields": {},
    }
    if not selected:
        return dict(result, status="no_pool")
    try:
        path = resolve(selected).resolve()
        if synthetic_source(path) or any(path == resolve(demo).resolve() for demo in demo_paths if demo):
            return dict(result, status="demo_pool")
        rows = read_instructor_pool(path, [])
    except DuplicateInstructorID as exc:
        if exc.instructor_id.isascii() and exc.instructor_id.isdigit():
            return dict(result, status="duplicate_ids", duplicate_ids=[exc.instructor_id])
        return dict(result, status="invalid_pool")
    except Exception:
        # File, CSV and workbook errors can include paths or row contents.
        return dict(result, status="invalid_pool")

    if not rows:
        return dict(result, status="invalid_pool")
    selected_ids = [iid for iid, row in rows.items() if available_for_slot(row)]
    if not selected_ids:
        return dict(result, status="no_pool")
    result["selected_ids"] = selected_ids
    if using_db:
        try:
            # SQLite's normal connection would create a missing database on read.
            if not repository.db_path.is_file():
                return dict(result, status="database_unavailable")
            profiles = {row["instructor_id"]: row for row in repository.list_instructors()}
        except Exception:
            return dict(result, status="database_unavailable")
        if not profiles:
            return dict(result, status="empty_database", missing_ids=selected_ids)
    else:
        profiles = rows
        required = {"first_name", "last_name", *STYLE_COLOR_PROFILE_COLUMNS, *_QUALIFICATIONS}
        if not required.issubset(rows[selected_ids[0]]):
            return dict(result, status="csv_needs_profiles")

    references = load_references()
    if not references["color_names"] or not references["style_names"]:
        return dict(result, status="references_unavailable")
    trait_ids = {"color": references["color_names"], "style": references["style_names"]}
    for instructor_id in selected_ids:
        profile = profiles.get(instructor_id)
        if profile is None:
            result["missing_ids"].append(instructor_id)
        elif missing := missing_instructor_fields(profile, trait_ids):
            result["incomplete_ids"].append(instructor_id)
            # Identify the fields to complete without returning names or values.
            result["missing_fields"][instructor_id] = missing
        else:
            result["complete_ids"].append(instructor_id)
    needs_completion = result["missing_ids"] or result["incomplete_ids"]
    return dict(result, status="needs_completion" if needs_completion else "complete")
