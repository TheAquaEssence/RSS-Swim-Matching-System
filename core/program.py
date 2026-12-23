"""Identify the program independently of swimmer skills."""
import re

_CATEGORY = re.compile(r"r[\W_]*s[\W_]*s|ready[\W_]*set[\W_]*swim", re.IGNORECASE)


def is_rss(label):
    """CAT 1 can contain other text before or after the program name."""
    return _CATEGORY.search(label or "") is not None


_TITLE = re.compile(r"\b(?:rss|ready[\W_]+set[\W_]+swim)\b", re.IGNORECASE)
PROGRAM_REVIEW = {"lesson", "conflict"}
PROGRAM_MESSAGES = {
    "capacity": "Only private or semi-private lessons are supported.",
    "category": "CAT 1 identifies a different program. Excluded from RSS matching.",
    "conflict": "The class title indicates RSS but CAT 1 disagrees. Verify the program.",
    "lesson": "CAT 1 is blank and the title does not identify RSS. Verify the program.",
}


def program_issue(category: str, title: str, size: str, *, confirmed: bool = False) -> str:
    """An empty result admits this booking to the remaining eligibility checks."""
    if size.strip().isdecimal() and int(size) > 2:
        return "capacity"
    if is_rss(category):
        return ""
    named = _TITLE.search(title) is not None
    if category.strip() and not named:
        return "category"
    if confirmed or (not category.strip() and named):
        return ""
    return "conflict" if named else "lesson"
