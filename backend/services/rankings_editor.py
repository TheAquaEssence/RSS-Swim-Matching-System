"""Validate ranking edits and construct CSV rows from in-memory input."""

from collections.abc import Mapping, Sequence
from typing import Any


class InvalidRankings(ValueError):
    """A ranking edit that cannot be applied."""


def validate_ranking_order(
    items: Sequence[Mapping[str, Any]],
    swimmer_types: Sequence[Mapping[str, Any]],
) -> None:
    """Require each swimmer type to rank every submitted item exactly once."""
    if not swimmer_types or not items:
        raise InvalidRankings("Rankings payload must include items and swimmer types")
    expected_keys = {item["client_key"].strip() for item in items}
    if len(expected_keys) != len(items):
        raise InvalidRankings("Each rankings item needs a unique key")
    for swimmer_type in swimmer_types:
        keys = swimmer_type["item_keys"]
        if len(keys) != len(expected_keys) or set(keys) != expected_keys:
            raise InvalidRankings("Each swimmer type must rank every item exactly once")


def build_ranking_rows(
    items: Sequence[Mapping[str, Any]],
    swimmer_types: Sequence[Mapping[str, Any]],
    lookup_headers: list[str],
    lookup_rows: list[dict],
    item_id_col: str,
    item_name_col: str,
) -> tuple[list[dict], list[dict], bool]:
    """Apply a validated ranking order and return lookup rows, rankings and a change flag."""
    if item_id_col not in lookup_headers or item_name_col not in lookup_headers:
        raise InvalidRankings("Lookup file has an invalid schema")

    existing_by_id = {
        str(row.get(item_id_col, "")).strip(): row
        for row in lookup_rows
        if str(row.get(item_id_col, "")).strip()
    }
    used_ids = set(existing_by_id)
    numeric_ids = [int(value) for value in used_ids if value.isdigit()]
    next_id = max(numeric_ids, default=0) + 1
    used_names = {
        str(row.get(item_name_col, "")).strip().casefold()
        for row in lookup_rows
        if str(row.get(item_name_col, "")).strip()
    }
    item_ids_by_key: dict[str, str] = {}
    kept_existing_ids: set[str] = set()
    new_lookup_rows: list[dict] = []
    for item in items:
        client_key = item["client_key"].strip()
        name = item["name"].strip()
        raw_id = str(item.get("id") or "").strip()
        if raw_id:
            if raw_id not in existing_by_id:
                raise InvalidRankings("Rankings item references an unknown lookup ID")
            assigned_id = raw_id
            kept_existing_ids.add(raw_id)
        else:
            normalized_name = name.casefold()
            if normalized_name in used_names:
                raise InvalidRankings("Rankings item name already exists")
            while str(next_id) in used_ids:
                next_id += 1
            assigned_id = str(next_id)
            next_id += 1
            used_ids.add(assigned_id)
            used_names.add(normalized_name)
            new_row = {header: "" for header in lookup_headers}
            new_row[item_id_col] = assigned_id
            new_row[item_name_col] = name
            new_lookup_rows.append(new_row)
        item_ids_by_key[client_key] = assigned_id

    ranking_rows = []
    for swimmer_type in swimmer_types:
        for rank, key in enumerate(swimmer_type["item_keys"], start=1):
            ranking_rows.append({
                "swimmer_type_id": str(swimmer_type["id"]),
                item_id_col: item_ids_by_key[key],
                "rank": str(rank),
            })

    updated_lookup_rows = [
        row
        for row in lookup_rows
        if str(row.get(item_id_col, "")).strip() in kept_existing_ids
    ] + new_lookup_rows
    lookup_updated = bool(new_lookup_rows) or len(updated_lookup_rows) != len(lookup_rows)
    return updated_lookup_rows, ranking_rows, lookup_updated
