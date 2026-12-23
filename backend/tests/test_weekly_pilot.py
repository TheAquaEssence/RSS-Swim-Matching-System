"""Synthetic checks for dated pool selection and independent weekly pilot runs."""

import csv
import io
import json
from datetime import date
from pathlib import Path
import subprocess
import sys

import pytest

from backend.jackrabbit_bundle import CLASSES_FILE, PAIRINGS_FILE, STUDENTS_FILE, parse_jackrabbit_bundle
from backend.tests.roster_support import _complete_files, _csv_text, _v2_students, make_bundle
from backend.weekly_pilot import availability, weekly_slots

MONDAY = date(2026, 9, 7)
HEADER = "instructor_id,date,start_time,end_time\n"


def week(times, *, version=1):
    files = _complete_files()
    sample = list(csv.reader(io.StringIO(files[CLASSES_FILE])))[1]
    classes, links = [], []
    for number, (day, start, end) in enumerate(times):
        row = sample.copy()
        row[0] = f"0020{number}"
        row[4:7] = day, start, end
        classes.append(row)
        links.append(["00101", row[0], "", "", "", "active"])
    files[CLASSES_FILE] = _csv_text(CLASSES_FILE, classes)
    files[PAIRINGS_FILE] = _csv_text(PAIRINGS_FILE, links)
    if version == 2:
        files[STUDENTS_FILE] = _v2_students("captured", "blank")
    return make_bundle(files=files, version=version)


def test_dated_full_coverage_and_repeat_swimmers_across_slots():
    bundle = parse_jackrabbit_bundle(week([
        ("Tue", "16:00", "16:30"), ("Mon", "04:00 PM", "04:30 PM"), ("Mon", "16:30", "17:00"),
    ]))
    ranges = availability(HEADER + "00301,2026-09-07,16:00,17:00\n00302,2026-09-07,16:01,16:30\n", MONDAY)
    slots, _ = weekly_slots(bundle, MONDAY, ranges)
    assert [s.pool for s in slots] == [{"00301"}, {"00301"}, set()]
    assert all(not s.overlap and s.roster().counts["swimmers"] == 1 for s in slots)


def test_dated_week_uses_title_only_for_blank_category():
    data = json.loads(week([("Mon", "16:00", "16:30"), ("Mon", "16:30", "17:00")]))
    rows = list(csv.reader(io.StringIO(data["files"][CLASSES_FILE])))[1:]
    rows[0][12], rows[1][12] = "", "Water Fitness"
    data["files"][CLASSES_FILE] = _csv_text(CLASSES_FILE, rows)
    slots, warnings = weekly_slots(parse_jackrabbit_bundle(json.dumps(data).encode()), MONDAY, {})
    assert [slot.start for slot in slots] == [960]
    assert any("CAT 1 disagrees" in warning for warning in warnings)


def test_overlap_marks_both_slots_and_preserves_other_days():
    bundle = parse_jackrabbit_bundle(week([
        ("Mon", "16:00", "16:30"), ("Mon", "16:15", "16:45"), ("Tue", "16:00", "16:30"),
    ]))
    slots, _ = weekly_slots(bundle, MONDAY, {})
    assert [s.overlap for s in slots] == [True, True, False]


@pytest.mark.parametrize("row", [
    "00301,2026-09-14,16:00,17:00", "00301,2026-09-07,17:00,16:00",
    "00301,2026-09-07,16:00", "00301,2026-09-07,16:00,25:00", "bad,2026-09-07,16:00,17:00",
])
def test_rejects_invalid_availability(row):
    with pytest.raises(ValueError, match="availability row"):
        availability(HEADER + row, MONDAY)


def test_week_command_does_not_fall_back_to_class_instructor(tmp_path):
    files = _complete_files()
    files[CLASSES_FILE] = _csv_text(CLASSES_FILE, [
        ["00202", "Synthetic", "00301", "Grace Coach", "Mon", "15:30", "16:00", "Pool",
         "Active", "Fall", "9/1/2026", "12/1/2026", "RSS", "1", "2"],
        ["00201", "Synthetic", "00301", "Grace Coach", "Mon", "16:00", "16:30", "Pool",
         "Active", "Fall", "9/1/2026", "12/1/2026", "RSS", "1", "2"],
    ])
    files[PAIRINGS_FILE] = _csv_text(PAIRINGS_FILE, [
        ["00101", cid, "", "", "", "active"] for cid in ("00201", "00202")
    ])
    # A verified description requires an adapted-qualified instructor.
    students = list(csv.reader(io.StringIO(files[STUDENTS_FILE])))[1:]
    students[0][-1] = "Synthetic support"
    files[STUDENTS_FILE] = _csv_text(STUDENTS_FILE, students)
    bundle = tmp_path / "bundle.json"
    bundle.write_bytes(make_bundle(files=files))
    profiles = tmp_path / "profiles.csv"
    profiles.write_text(
        "instructor_id,first_name,last_name,primary_color_id,secondary_color_id,primary_style_id,"
        "secondary_style_id,is_team_captain,can_teach_NL,can_teach_babies,can_teach_adults,can_teach_adapted\n"
        "00301,Grace,Coach,1,2,1,2,0,0,0,0,1\n00302,Robin,Coach,1,2,1,2,0,0,0,0,1\n",
        encoding="utf-8",
    )
    shifts = tmp_path / "availability.csv"
    shifts.write_text(HEADER + "00302,2026-09-07,16:00,16:30\n", encoding="utf-8")
    output = tmp_path / "pilot"
    command = subprocess.run([
        sys.executable, "-m", "scripts.weekly_pilot", "--bundle", str(bundle),
        "--availability", str(shifts), "--profiles", str(profiles), "--choice", "reassign",
        "--monday", MONDAY.isoformat(), "--no-history", "--output", str(output),
    ], cwd=Path(__file__).resolve().parents[2], timeout=90)
    assert command.returncode == 1
    with (output / "summary.csv").open(encoding="utf-8") as report:
        first, second = csv.DictReader(report)
    assert first["status"] == "review" and first["assigned_groups"] == "0"
    assert second["status"] == "complete" and second["assigned_groups"] == "1"
    skipped = output / "2026-09-07_1530"
    assert "No confirmed availability" in json.loads((skipped / "review.json").read_text())["error"]
    assert (skipped / "enrollment.csv").is_file()
    with (output / "2026-09-07_1600" / "classes_filled.csv").open(encoding="utf-8") as result:
        booking, = csv.DictReader(result)
    assert booking["instructor_id"] == "00302"
