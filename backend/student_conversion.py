"""Source-specific student fields."""


def normalize_needs(
    row: dict, column: str | None, captured: bool | None,
) -> tuple[bool | str, str]:
    """Return eligibility and the independent description, preserving unknowns."""
    raw = row.get(column) if column else None
    if raw is None or captured is False:
        return "", ""
    value = raw.strip()
    if not value:
        return (False if captured is True else ""), ""

    if column.strip().lower().replace("_", " ") in {"has special needs", "adapted"}:
        flag = value.casefold()
        if flag in {"true", "yes", "y", "1"}:
            return True, ""
        if flag in {"false", "no", "n", "0"}:
            return False, ""
        return "", ""
    return True, raw
