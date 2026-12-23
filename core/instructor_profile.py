"""Read instructor profiles field by field. Unknown is never a confirmed No."""

NAMES = ("first_name", "last_name")
TRAITS = ("primary_color_id", "secondary_color_id", "primary_style_id", "secondary_style_id")
QUALIFICATIONS = ("can_teach_babies", "can_teach_adults", "can_teach_adapted")
PROFILE_FIELDS = TRAITS + QUALIFICATIONS

_YES = {"1", "true", "t", "yes", "y", "x"}
_NO = {"0", "false", "f", "no", "n"}
_PARTIAL = "2"


def _text(value):
    return "" if value is None else str(value).strip()


def is_placeholder(row):
    """Report rows whose profile values nobody confirmed.

    A profile_source of 2 marks a partly completed profile. Its values are real.
    """
    source = _text(row.get("profile_source"))
    if source == _PARTIAL:
        return False
    return source not in {"", "0"} or _text(row.get("used_default_profile")).lower() not in {"", *_NO}


def permission(value):
    """Return True, False or None for blank, unreadable and unknown values."""
    text = _text(value).lower()
    return True if text in _YES or text == "1.0" else False if text in _NO or text == "0.0" else None


def clean(row, trait_ids=None):
    """Return the names and the profile values that can be relied on, blank when unknown."""
    result = {field: _text(row.get(field)) for field in NAMES}
    placeholder = is_placeholder(row)
    for field in TRAITS:
        value = "" if placeholder else _text(row.get(field))
        known = trait_ids is None or value in trait_ids[field.split("_")[1]]
        result[field] = value if known else ""
    for field in QUALIFICATIONS:
        allowed = None if placeholder else permission(row.get(field))
        result[field] = "" if allowed is None else str(int(allowed))
    return result


def missing_fields(row, trait_ids):
    """List blank or unusable fields for staff to complete."""
    return [field for field, value in clean(row, trait_ids).items() if not value]
