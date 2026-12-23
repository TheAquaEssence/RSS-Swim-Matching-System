"""Decision 29 levels and the approved age rules, checked without the app."""

import json

import pytest

from core.age import assess, correct, pair_gap
from core.rss_level import Level, booked_level, named_levels, pair_outcome, record_level, resolve, resolve_booking

FALL = dict(day_of_week="Monday", start_date="2026-09-07", end_date="2026-12-14")


def needs(row, booking=FALL):
    facts = assess(row, booking)
    return facts.needs_baby, facts.needs_adult


@pytest.mark.parametrize("born,expected", [
    ("2024-03-07", (False, False)),  # 30 months on the first lesson
    ("2024-03-08", (True, False)),   # one day short on the first lesson
    ("2024-06-01", (True, False)),   # turns 30 months during the series
    ("2008-12-15", (False, False)),  # turns 18 the day after the last lesson
    ("2008-12-14", (False, True)),   # turns 18 on the last lesson
    ("2008-10-01", (False, True)),
    ("2019-01-02", (False, False)),
])
def test_date_of_birth_is_checked_on_every_lesson(born, expected):
    assert needs({"dob": born}) == expected


def test_lesson_dates_follow_the_listed_weekdays():
    # The class ends on a Sunday, but its last lesson is the Wednesday before it.
    row = {"dob": "2008-12-16"}
    booking = dict(FALL, day_of_week="Monday, Wednesday", end_date="2026-12-20")
    assert needs(row, booking) == (False, True)
    assert needs(row, dict(booking, day_of_week="Monday")) == (False, False)


@pytest.mark.parametrize("born,first,expected", [
    ("2024-02-29", "2026-08-29", False), ("2023-08-31", "2026-02-28", True), ("2023-08-31", "2026-03-01", False),
])
def test_month_ends_use_the_calendar(born, first, expected):
    from datetime import date
    day = date.fromisoformat(first)
    booking = dict(day_of_week=day.strftime("%A"), start_date=first, end_date=first)
    assert assess({"dob": born}, booking).needs_baby is expected


@pytest.mark.parametrize("row,expected", [
    (dict(age="2", age_precision="years"), (True, False)),
    (dict(age="17", age_precision="years"), (False, True)),
    (dict(age="9", age_precision="years"), (False, False)),
    # 2 years 6 months on a known date is past 30 months. The day before it might not be.
    (dict(age="2.5", age_precision="months", age_reference_date="2026-09-07"), (False, False)),
    (dict(age="2.5", age_precision="months", age_reference_date="2026-09-08"), (True, False)),
    (dict(age="17.6666", age_precision="months", age_reference_date="2026-09-07"), (False, True)),
    (dict(age="17.5", age_precision="months", age_reference_date="2026-09-07"), (False, False)),
    (dict(age="2.5"), (False, False)),
    (dict(age="18"), (False, True)),
    ({}, (True, True)),
])
def test_supplied_age_uses_every_plausible_value(row, expected):
    assert needs(row) == expected


def test_conflicting_sources_need_both_until_staff_confirm():
    row = dict(dob="2008-01-01", age="2", age_precision="years", age_reference_date="2026-09-01")
    facts = assess(row, FALL)
    assert (facts.needs_baby, facts.needs_adult) == (True, True)
    assert facts.source == "dob" and "age_conflict" in facts.concerns
    confirmed = dict(row)
    correct(confirmed, "dob", "2008-01-01")
    assert needs(confirmed) == (False, True)
    entered = dict(row)
    correct(entered, "age", "9")
    assert needs(entered) == (False, False)


def test_ages_on_different_dates_allow_for_elapsed_time():
    row = dict(dob="2019-01-02", age="6", age_precision="years", age_reference_date="2025-06-01")
    assert not assess(row, FALL).concerns
    assert "age_conflict" in assess(dict(row, age_reference_date="2026-06-01"), FALL).concerns


def test_unknown_failed_and_invalid_age_stay_distinct():
    assert assess({"age_capture": "failed"}, FALL).concerns == ("age_failed",)
    assert assess({}, FALL).concerns == ("age_unknown",)
    invalid = assess({"dob": "2030-01-01", "age": "7", "age_precision": "years"}, FALL)
    assert invalid.concerns == ("invalid_dob", "age_fallback") and invalid.shown == 7


@pytest.mark.parametrize("first,second,expected", [
    (dict(dob="2018-05-01"), dict(dob="2020-05-01"), ""),
    (dict(dob="2018-05-01"), dict(dob="2020-05-02"), "over"),
    (dict(age="7"), dict(age="9"), ""),
    (dict(age="7"), dict(age="9.1"), "over"),
    (dict(age="7", age_precision="years"), dict(age="8", age_precision="years"), ""),
    (dict(age="7", age_precision="years"), dict(age="9", age_precision="years"), "unknown"),
    (dict(age="7", age_precision="years"), dict(age="12", age_precision="years"), "over"),
    (dict(dob="2018-05-01"), {}, "unknown"),
])
def test_pair_age_gap_is_only_classified(first, second, expected):
    a, b = assess(first, FALL), assess(second, FALL)
    assert pair_gap(a, b) == pair_gap(b, a) == expected


@pytest.mark.parametrize("name,levels", [
    ("RSS 4", {4}), ("Ready Set Swim Level 5 - Monday", {5}), ("RSS 4/5 Mon", {4, 5}), ("RSS 4 & RSS 6", {4, 6}),
    ("RSS 4 - 5:30 PM", {4}), ("RSS 4 - 5 pm", {4}), ("RSS 4-5", {4, 5}), ("Mon 4:30 RSS 12", {12}),
    ("Lesson 4", set()), ("RSS Monday 4:30", set()), ("RSS 2026", set()), ("Aqua RSS4", {4}), ("CROSS 4", set()),
])
def test_class_names_state_whole_rss_levels(name, levels):
    assert named_levels(name) == levels


def test_only_one_valid_level_supports_a_provisional_choice():
    assert booked_level("RSS 4") == 4
    assert booked_level("RSS 4/5") is None and booked_level("RSS 13") is None and booked_level("") is None


def test_parent_labels_need_an_rss_program_or_name():
    assert record_level("Ready Set Swim", "Level 4") == record_level("Other", "RSS 4") == 4
    assert record_level("Ready Set Swim", "4") == 4
    assert record_level("Adult Fitness", "Level 4") is None
    assert record_level("Ready Set Swim", "Babies") == 0


def evidence(*records, capture=None):
    return {"capture": capture or ("complete" if records else "empty"), "records": [list(r) for r in records]}


S, U, A = "started", "unstarted", "attained"


@pytest.mark.parametrize("found,name,level,source,hold", [
    (evidence((4, S, "01")), "RSS 4", 4, "active", ""),
    (evidence((4, S, ""), (4, S, "01"), (3, A, "01")), "Lesson", 4, "active", ""),
    (evidence((4, S, "")), "RSS 6", 6, "booked_conflict", ""),
    (evidence((4, S, "")), "RSS 5/6", None, "conflict", "conflict"),
    (evidence((5, S, "01"), (6, S, "02")), "RSS 5", 5, "linked", ""),
    (evidence((5, S, "01"), (6, S, "")), "RSS 6", None, "conflict", "conflict"),
    (evidence((5, S, "01"), (6, S, "01")), "RSS 5", None, "candidates", "multiple"),
    (evidence((5, S, ""), (6, S, "02")), "RSS 5", 5, "booked_candidate", ""),
    (evidence((5, S, ""), (6, S, "")), "RSS 5/6", None, "candidates", "multiple"),
    (evidence((5, S, ""), (6, S, "")), "RSS 7", None, "candidates", "multiple"),
    (evidence(), "RSS 4", 4, "booked_empty", ""),
    (evidence(), "Lesson", None, "empty", "unconfirmed"),
    (evidence((3, A, ""), (4, A, "01")), "RSS 5", 5, "booked_completed", ""),
    (evidence((4, A, "")), "Lesson", None, "completed", "completed"),
    (evidence((5, U, "")), "RSS 5", 5, "booked_candidate", ""),
    (evidence((5, U, "01"), (6, S, "")), "RSS 5", 5, "linked", ""),
    (evidence((None, "other", "")), "RSS 5", None, "other", "non_rss"),
    (evidence(capture="failed"), "RSS 5", 5, "booked_failed", ""),
    (evidence(capture="failed"), "RSS 5/6", None, "failed", "incomplete"),
    (evidence(capture="incomplete"), "Lesson", None, "failed", "incomplete"),
    (evidence(capture="not_captured"), "RSS 5", 5, "booked_not_captured", ""),
    (evidence((4, "unknown", "")), "RSS 5", 5, "booked_failed", ""),
    (None, "RSS 5", None, "unverified", "unconfirmed"),
])
def test_level_for_one_booking(found, name, level, source, hold):
    choice = resolve(found, "01", name)
    assert (choice.level, choice.source, choice.hold) == (level, source, hold)
    # Row order never decides a level.
    if found:
        assert resolve(evidence(*reversed(found["records"]), capture=found["capture"]), "01", name) == choice


@pytest.mark.parametrize("partner,outcome", [(5, "within"), (4, "mixed"), (6, "mixed"), (7, "mixed"), (9, "over")])
def test_a_level_conflict_holds_only_when_it_decides_the_pair(partner, outcome):
    conflict = resolve(evidence((4, S, "")), "01", "RSS 6")
    known = Level(partner, "active", (partner,))
    assert pair_outcome(conflict, known, 1) == outcome
    after = resolve_booking({"a": conflict, "b": known})
    assert after["b"] == known
    assert after["a"].hold == ("pair" if outcome == "mixed" else "")
    assert after["a"].possible == (4, 6)
    json.dumps(after["a"].options)
