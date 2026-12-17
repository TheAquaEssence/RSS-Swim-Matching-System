"""
Parse swimmer notes fields into structured keyword mappings.

NOTE: This parser is designed for Jackrabbit-shaped import data. Synthetic
fixtures may omit these free-text patterns, so note-driven assignment behavior
is covered by focused tests rather than assumed in every generated dataset.

Recognized patterns:
  prefer <name>   — swimmer prefers this instructor
  avoid <name>    — swimmer prefers not to have this instructor
  no <name>       — synonym for avoid
  always <name>   — stronger preference, subject to eligibility and capacity
  never <name>    — swimmer must not be assigned to this instructor
"""

import re
from typing import Dict, List

from .config import NOTES_BOOSTS


_KEYWORD_MAP = {
    'prefer': 'prefer',
    'avoid': 'avoid',
    'no': 'avoid',      # synonym
    'always': 'always',
    'never': 'never',
}

# Matches: keyword followed by the rest of the clause (until ; or end)
_PATTERN = re.compile(
    r'\b(prefer|avoid|no|always|never)\b\s+([^;]+)',
    re.IGNORECASE
)


def request_needs_review(notes: str) -> bool:
    """Flag incomplete or conflicting clauses without changing solver exclusions."""
    if not notes:
        return False
    directions: dict[str, bool] = {}
    for clause in notes.split(";"):
        clause = clause.strip()
        if not clause:
            continue
        match = _PATTERN.fullmatch(clause)
        if not match:
            return True
        name = match[2].strip()
        if len(name.split()) < 2 or _PATTERN.search(name):
            return True
        positive = _KEYWORD_MAP[match[1].lower()] in {"prefer", "always"}
        if directions.setdefault(name.casefold(), positive) != positive:
            return True
    return not directions


def parse_notes(notes: str) -> Dict[str, List[str]]:
    """
    Parse a notes string into a dict of {category: [instructor_name, ...]}.

    Returns:
        {
            'prefer': [...],
            'avoid': [...],   # 'no' is merged here
            'always': [...],
            'never': [...],
        }
    """
    result: Dict[str, List[str]] = {
        'prefer': [],
        'avoid': [],
        'always': [],
        'never': [],
    }

    for match in _PATTERN.finditer(notes):
        keyword = match.group(1).lower()
        name = match.group(2).strip().rstrip(';').strip()
        category = _KEYWORD_MAP[keyword]
        if name:
            result[category].append(name)

    return result


def apply_request_bonus(score: float, instructor_name: str, *member_requests: Dict[str, List[str]]) -> float:
    """Apply the strongest matching request once per fixed booking."""
    boost = 0
    for parsed in member_requests:
        if instructor_name in parsed["always"]:
            boost = max(boost, NOTES_BOOSTS["always_bonus"])
        elif instructor_name in parsed["prefer"]:
            boost = max(boost, NOTES_BOOSTS["prefer_bonus"])
    return min(score + boost, 100.0)


def notes_exclude_instructor(notes: str, instructor_name: str) -> bool:
    """Match full names consistently in fixed assignments and explanations."""
    parsed = parse_notes(notes)
    target = instructor_name.strip().casefold()
    return any(name.casefold() == target for name in parsed["avoid"] + parsed["never"])
