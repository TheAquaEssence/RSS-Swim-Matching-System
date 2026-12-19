"""Retirement is metadata on a colour or style, independent of its ID."""

from collections.abc import Mapping


def is_retired(row: Mapping[str, str]) -> bool:
    return str(row.get("retired", "")).strip().casefold() in {"1", "true", "yes"}


def reference_label(row: Mapping[str, str], name_column: str) -> str:
    name = row[name_column]
    return f"{name} (retired)" if is_retired(row) else name
