"""Detect that saved data changed after an editor loaded it."""

import hashlib
import json


class StaleEdit(ValueError):
    """The saved value is no longer the one the operator reviewed. Nothing was written."""

    def __init__(self, message="Saved data changed after it was opened. Reload it before saving."):
        super().__init__(message)


def digest(value) -> str:
    """Identify JSON-compatible data by content."""
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def require_current(expected: str | None, actual: str) -> None:
    """Clients that predate version checks send none and keep their behavior."""
    if expected is not None and expected != actual:
        raise StaleEdit
