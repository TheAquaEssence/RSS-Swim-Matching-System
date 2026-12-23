"""Source labels and staff permissions must be unambiguous before matching."""

import pytest

from core.instructor_profile import clean
from core.program import is_rss
from core.roster_scope import parse_days


@pytest.mark.parametrize("label,known", [
    ("RSS", True), ("r.s.s.", True), ("Ready, Set, Swim!", True), ("READY-SET-SWIM", True), ("RSS Camp", True),
    ("RSS spring 26/winter 27", True), ("RSS Winter 2027", True),
    ("Ready, Set, Swim! – Fall 26 / Spring 2027", True), ("r.s.s. summer", True),
    ("Winnipeg RSS Private", True), ("Term 2 Ready Set Swim Lessons", True),
    ("RSS Spring 26 / Water Fitness", True), ("Water Fitness", False),
    ("", False), ("Swim lessons", False),
])
def test_program_label_contains_rss(label, known):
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


@pytest.mark.parametrize("category,title,issue", [
    ("RSS", "Beginner", ""), ("Ready, Set, Swim!", "Beginner", ""),
    ("", "RSS 5 Saturday", ""), (" ", "Saturday (ready-set-swim)", ""),
    ("", "First Ready, Set, Swim! lesson", ""), ("", "CROSS training", "lesson"),
    ("", "XRSS beginners", "lesson"), ("", "RSSchool", "lesson"),
    ("", "Ready Set Swimmer", "lesson"), ("", "Beginner", "lesson"),
    ("Water Fitness", "RSS 3 Monday", "conflict"), ("Water Fitness", "Aerobics", "category"),
    ("Swim lessons", "Beginner", "category"),
])
def test_program_identification(category, title, issue):
    from core.program import program_issue
    assert program_issue(category, title, "2") == issue
    assert program_issue(category, title, "6", confirmed=True) == "capacity"
