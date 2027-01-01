"""Profile reader module for swimmer and instructor CSV data.

Reads swimmer/instructor CSVs, resolves foreign-key IDs to human-readable
names using reference CSVs, and can write a combined profiles.json file.
"""

import json
from pathlib import Path
from typing import Any, Optional, Union

import pandas as pd

from core.reference_values import reference_label
from core.swimmer_types import coerce_swimmer_type_id


NOT_SET = "Not set"


def _load_lookup(path: Optional[Union[str, Path]], key_col: str, value_col: str) -> dict:
    """Load a reference CSV and return a dict mapping key_col -> value_col."""
    if path is None:
        return {}
    path = Path(path)
    if not path.exists():
        return {}
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    return {row[key_col].strip(): reference_label(row, value_col) for row in df.to_dict("records")}


def _safe_int_or_none(val: Any) -> Optional[int]:
    """Convert a value to int, or return None if empty/NaN."""
    if pd.isna(val) or val == "" or val == "nan":
        return None
    return int(float(val))


def _safe_id(val: Any) -> str:
    """Return an external identifier without numeric coercion."""
    identifier = str(val).strip()
    if not identifier:
        raise ValueError("External identifier cannot be blank")
    return identifier


def _safe_bool(val: Any) -> bool:
    """Convert common CSV boolean encodings without numeric ID coercion."""
    if isinstance(val, bool):
        return val
    normalized = str(val).strip().casefold()
    if normalized in {"1", "true", "yes", "y"}:
        return True
    if normalized in {"0", "false", "no", "n", ""}:
        return False
    raise ValueError(f"Invalid boolean value: {val!r}")


def _optional_bool(val: Any) -> Optional[bool]:
    """Keep a blank value unknown instead of reporting a confirmed negative."""
    return None if str(val).strip() == "" else _safe_bool(val)


def build_swimmer_profile(row, type_lookup: dict) -> dict:
    """Select review fields from one swimmer row, including incomplete profiles."""
    type_id = coerce_swimmer_type_id(
        row.get("swimmer_type_id"), type_lookup, allow_invalid_passthrough=True,
    )
    sid = _safe_id(row["swimmer_id"])
    needs = row["has_special_needs"].strip()
    age = row["age"].strip()
    return {
        "swimmer_id": sid,
        "first_name": str(row["first_name"]),
        "last_name": str(row["last_name"]),
        "name": f"{row['first_name']} {row['last_name']}".strip() or sid,
        "swimmer_type_id": type_id,
        "swimmer_type_name": type_lookup.get(type_id, f"Type {type_id}") if type_id is not None else None,
        "age": float(age) if age else None,
        "has_special_needs": _safe_bool(needs) if needs else None,
        "blocked_instructors": str(row.get("blocked_instructors") or "").split(),
        "special_needs_details": row.get("special_needs_details", ""),
        "pair_id": _safe_int_or_none(row.get("pair_id")),
    }


def build_profiles(
    swimmers_path: Union[str, Path],
    instructors_path: Union[str, Path],
    colors_path: Optional[Union[str, Path]] = None,
    styles_path: Optional[Union[str, Path]] = None,
    types_path: Optional[Union[str, Path]] = None,
) -> dict:
    """Build swimmer and instructor profile dicts from CSV files.

    Foreign-key IDs are resolved to human-readable names using the reference
    CSVs. If a reference CSV is not provided or missing, fallback strings
    like "Type {id}", "Color {id}", "Style {id}" are used.

    Returns:
        dict with "swimmers" and "instructors" keys, each a dict keyed by
        string ID (e.g. {"swimmers": {"101": {...}, "102": {...}}, ...}).
    """
    # Load reference lookups
    type_lookup = _load_lookup(types_path, "swimmer_type_id", "swimmer_type_name")
    color_lookup = _load_lookup(colors_path, "color_id", "color_name")
    style_lookup = _load_lookup(styles_path, "style_id", "style_name")

    # Build swimmer profiles
    swimmers_df = pd.read_csv(swimmers_path, dtype=str, keep_default_na=False)
    swimmers = {}
    for _, row in swimmers_df.iterrows():
        profile = build_swimmer_profile(row, type_lookup)
        swimmers[profile["swimmer_id"]] = profile

    # Build instructor profiles
    instructors_df = pd.read_csv(instructors_path, dtype=str, keep_default_na=False)
    instructors = {}
    for _, row in instructors_df.iterrows():
        pc_id = str(row["primary_color_id"]).strip() or None
        sc_id = str(row["secondary_color_id"]).strip() or None
        ps_id = str(row["primary_style_id"]).strip() or None
        ss_id = str(row["secondary_style_id"]).strip() or None
        iid = _safe_id(row["instructor_id"])
        instructors[iid] = {
            "instructor_id": iid,
            "first_name": str(row["first_name"]),
            "last_name": str(row["last_name"]),
            "name": f"{row['first_name']} {row['last_name']}".strip() or iid,
            "primary_color_id": pc_id,
            "primary_color_name": color_lookup.get(pc_id, f"Color {pc_id}" if pc_id else NOT_SET),
            "secondary_color_id": sc_id,
            "secondary_color_name": color_lookup.get(sc_id, f"Color {sc_id}" if sc_id else NOT_SET),
            "primary_style_id": ps_id,
            "primary_style_name": style_lookup.get(ps_id, f"Style {ps_id}" if ps_id else NOT_SET),
            "secondary_style_id": ss_id,
            "secondary_style_name": style_lookup.get(ss_id, f"Style {ss_id}" if ss_id else NOT_SET),
            "is_team_captain": _safe_bool(row["is_team_captain"]),
            "can_teach_NL": _safe_bool(row["can_teach_NL"]),
            "can_teach_babies": _optional_bool(row["can_teach_babies"]),
            "can_teach_adults": _optional_bool(row["can_teach_adults"]),
            "can_teach_adapted": _optional_bool(row["can_teach_adapted"]),
        }

    return {"swimmers": swimmers, "instructors": instructors}


def write_profiles_json(
    output_path: Union[str, Path],
    swimmers_path: Union[str, Path],
    instructors_path: Union[str, Path],
    colors_path: Optional[Union[str, Path]] = None,
    styles_path: Optional[Union[str, Path]] = None,
    types_path: Optional[Union[str, Path]] = None,
    *,
    review_profiles: Optional[dict] = None,
    assessed_ages: Optional[dict] = None,
) -> str:
    """Build profiles and write them to a JSON file.

    Creates parent directories if they don't exist.

    Returns:
        The absolute path to the written JSON file as a string.
    """
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    profiles = build_profiles(
        swimmers_path=swimmers_path,
        instructors_path=instructors_path,
        colors_path=colors_path,
        styles_path=styles_path,
        types_path=types_path,
    )

    # Lesson dates decide the age needs, and a swimmer file alone has no dates.
    for sid, (shown, needs) in (assessed_ages or {}).items():
        if sid in profiles["swimmers"]:
            profiles["swimmers"][sid].update(age=shown, age_needs=needs and list(needs))

    if review_profiles:
        profiles["swimmers"].update(review_profiles)

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(profiles, f, indent=2)

    return str(output_path.resolve())
