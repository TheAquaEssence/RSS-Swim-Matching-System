"""Source labels and staff permissions must be unambiguous before matching."""

import pytest

from core.instructor_profile import clean
from core.program import is_rss
from core.roster_scope import parse_days


@pytest.mark.parametrize("label,known", [
    ("RSS", True), ("r.s.s.", True), ("Ready, Set, Swim!", True), ("READY-SET-SWIM", True), ("RSS Camp", False),
    ("Not RSS", False), ("", False), ("Ready Set Swimmer", False),
])
def test_program_labels_compare_the_whole_name(label, known):
    assert is_rss(label) is known


@pytest.mark.parametrize("text,days", [
    ("Mon", ("Monday",)), ("Wed, Mon", ("Monday", "Wednesday")), ("Tues/Thurs", ("Tuesday", "Thursday")),
    ("Monday and Friday", ("Monday", "Friday")), ("Mon Mon", ()), ("Mon, soon", ()), ("", ()),
])
def test_weekday_lists(text, days):
    assert parse_days(text) == days


def test_partial_permissions_are_independent_and_placeholders_are_unknown():
    row = dict(used_default_profile="1", profile_source="2", can_teach_babies="yes", can_teach_adapted="no")
    profile = clean(row)
    assert profile["can_teach_babies"] == "1"
    assert profile["can_teach_adapted"] == "0"
    assert profile["can_teach_adults"] == ""
    assert not any(clean(dict(row, profile_source="1")).values())
