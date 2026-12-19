"""Build and validate the reference and ranking rows from an editor save."""

from collections.abc import Mapping, Sequence
from typing import Any

from core.reference_values import is_retired
from core.roster_scope import InputValidationError
from core.scoring.ranking_loader import reference_ids, validate_rankings


def draft_orders(
    rankings: list[dict], lookup: list[dict], types: list[dict], id_col: str,
) -> dict[str, list[str]]:
    """Preserve saved orders and put unranked retired items last for new types."""
    by_type: dict[str, list[tuple[int, str]]] = {}
    ids = [row[id_col].strip() for row in sorted(lookup, key=is_retired)]
    for row in rankings:
        item_id = (row.get(id_col) or "").strip()
        if item_id not in ids:
            continue
        try:
            rank = int(row.get("rank") or "")
        except ValueError:
            continue
        type_id = row.get("swimmer_type_id", "").strip()
        by_type.setdefault(type_id, []).append((rank, item_id))

    orders = {}
    for row in types:
        type_id = row.get("swimmer_type_id", "").strip()
        ranked = sorted(by_type.get(type_id, []), key=lambda entry: entry[0])
        orders[type_id] = list(dict.fromkeys([item_id for _, item_id in ranked] + ids))
    return orders


def build_ranking_rows(
    items: Sequence[Mapping[str, Any]],
    swimmer_types: Sequence[Mapping[str, Any]],
    lookup_headers: list[str],
    lookup_rows: list[dict],
    types_rows: list[dict],
    item_id_col: str,
    item_name_col: str,
) -> tuple[list[dict], list[dict], bool]:
    """Return the edited lookup and a validated, complete ranking matrix."""
    if item_id_col not in lookup_headers or item_name_col not in lookup_headers:
        raise InputValidationError("Lookup file has an invalid schema")

    used_ids = reference_ids(lookup_rows, item_id_col)
    existing_by_id = {row[item_id_col].strip(): row for row in lookup_rows}
    numeric_ids = [int(value) for value in used_ids if value.isascii() and value.isdigit()]
    next_id = max(numeric_ids, default=0) + 1
    used_names: set[str] = set()
    item_ids_by_key: dict[str, str] = {}
    updated_by_id: dict[str, dict] = {}
    for item in items:
        client_key = item["client_key"].strip()
        if client_key in item_ids_by_key:
            raise InputValidationError("Each rankings item needs a unique key")
        name = item["name"].strip()
        normalized_name = name.casefold()
        if normalized_name in used_names:
            raise InputValidationError("Rankings item name already exists")
        used_names.add(normalized_name)
        raw_id = str(item.get("id") or "").strip()
        if raw_id:
            if raw_id not in existing_by_id:
                raise InputValidationError(f"Rankings item references an unknown lookup ID {raw_id!r}")
            if raw_id in updated_by_id:
                raise InputValidationError(f"Duplicate rankings item ID {raw_id!r}")
            assigned_id = raw_id
            existing = existing_by_id[assigned_id]
            if is_retired(existing) and existing[item_name_col] != name:
                raise InputValidationError("Retired values cannot be renamed")
            row = existing if existing[item_name_col] == name else {**existing, item_name_col: name}
        else:
            assigned_id = str(next_id)
            next_id += 1
            row = dict.fromkeys(lookup_headers, "")
            row.update({item_id_col: assigned_id, item_name_col: name})
        updated_by_id[assigned_id] = row
        item_ids_by_key[client_key] = assigned_id

    if existing_by_id.keys() - updated_by_id.keys():
        raise InputValidationError("Saved values cannot be deleted. Retire them in Add / edit.")

    # Keep the lookup order separate from preferences, which can differ by swimmer type.
    updated_lookup_rows = [
        updated_by_id[item_id] for item_id in existing_by_id if item_id in updated_by_id
    ] + [row for item_id, row in updated_by_id.items() if item_id not in existing_by_id]
    item_ids = reference_ids(updated_lookup_rows, item_id_col)
    type_ids = reference_ids(types_rows, "swimmer_type_id")

    ranking_rows = []
    submitted_type_ids = set()
    for swimmer_type in swimmer_types:
        type_id = str(swimmer_type["id"]).strip()
        if type_id not in type_ids:
            raise InputValidationError(f"Rankings reference an unknown swimmer type ID {type_id!r}")
        if type_id in submitted_type_ids:
            raise InputValidationError(f"Duplicate rankings for swimmer type {type_id!r}")
        submitted_type_ids.add(type_id)
        for rank, key in enumerate(swimmer_type["item_keys"], start=1):
            if key not in item_ids_by_key:
                raise InputValidationError(f"Rankings reference an unknown item key {key!r}")
            ranking_rows.append({
                "swimmer_type_id": type_id,
                item_id_col: item_ids_by_key[key],
                "rank": str(rank),
            })

    validate_rankings(ranking_rows, item_id_col, item_ids, type_ids)
    return updated_lookup_rows, ranking_rows, updated_lookup_rows != lookup_rows
