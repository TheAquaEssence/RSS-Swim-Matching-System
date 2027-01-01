"""The replay hides what staff did, hides later classes and catches results that break a rule."""

import csv
import io
import json
from collections import Counter

import pytest

from backend.jackrabbit_bundle import CLASSES_FILE, PAIRINGS_FILE, PAST_CLASSES_FILE, STUDENTS_FILE
from backend.tests.roster_support import _csv_text, _v4_files, make_bundle
from backend.tests.test_eligibility_review import ALL, pool
from backend.tests.test_past_classes import past, past_csv
from data_generation import replay_slots
from data_generation.replay_slots import REASONS, Replay, known_at_start, replay
from data_generation.slot_cases import KINDS, make_slot, solve


def finished(case, chosen):
    return Replay(case.singles, case.pairs, case.staff, case.history, case.evidence, chosen, case, case)


def cases():
    for kind in KINDS:
        for size in (4, 9):
            for seed in range(6):
                case = make_slot(kind, size, seed)
                matches, _ = solve(case, "flow")
                yield finished(case, {cid: m["instructor_id"] for cid, m in matches.items()})


def test_real_results_follow_the_rules_and_every_difference_has_a_reason():
    seen = Counter()
    for slot in cases():
        assert slot.problems() == []
        seen.update(slot.reason(cid, iid) for cid in slot.members for iid in slot.staff)
    assert not seen["unexplained"]
    # Only an export or an instructor file can cause the other reasons.
    assert seen.keys() == REASONS.keys() - {"unexplained", "no_reference", "held", "no_record"}


def test_broken_results_are_caught():
    caught = Counter()
    for slot in cases():
        good, ranks, backups = slot.chosen, slot.plan.ranks, slot.plan.backups
        idle = sorted(slot.staff.keys() - set(good.values()))
        for cid, iid in good.items():
            slot.chosen = {c: i for c, i in good.items() if c != cid}
            assert any(f"booking {cid}: left open" in text for text in slot.problems())
            caught["open"] += 1
            for other in idle:
                slot.chosen = {**good, cid: other}
                found = " ".join(slot.problems())
                if other not in slot.allowed[cid]:
                    assert f"booking {cid}: instructor {other} is not allowed" in found
                    caught["unqualified"] += 1
                elif (cid, iid) in ranks:
                    assert f"booking {cid}: lost its most recent instructor {iid}" in found
                    caught["protected"] += 1
                elif (cid, iid) in backups and (cid, other) not in backups:
                    assert f"booking {cid}: past instructor {iid} was free" in found
                    caught["backup"] += 1
        if len(good) > 1:
            first, second, *_ = good
            slot.chosen = {**good, first: good[second]}
            assert "an instructor has two bookings" in slot.problems()
    assert min(caught[k] for k in ("open", "unqualified", "protected", "backup")) >= 5, caught


def test_a_tie_that_an_unknown_type_decided_is_reported():
    for seed in range(200):
        case = make_slot("tied", 9, seed)
        for row, *_ in [*case.singles, *case.pairs]:
            row.booking_type = "unknown"
        matches, _ = solve(case, "flow")
        slot = finished(case, {cid: m["instructor_id"] for cid, m in matches.items()})
        if found := slot.problems():
            break
    assert all("its type is unknown" in text for text in found) and found
    lost = found[0].split(":")[0].removeprefix("booking ")
    for row, *_ in case.singles:
        row.booking_type = "private"
    matches, _ = solve(case, "flow")
    slot = finished(case, {cid: m["instructor_id"] for cid, m in matches.items()})
    assert slot.problems() == [] and (lost, matches[lost]["instructor_id"]) in slot.plan.ranks


def export(past_rows, staff=("00301", "00302", "00303")):
    """One Monday slot from 7 September 2026 with one swimmer per booking."""
    files = _v4_files(needs="")
    header, student = csv.reader(io.StringIO(files[STUDENTS_FILE], newline=""))
    people, classes, links = io.StringIO(newline=""), [], []
    writer = csv.writer(people)
    writer.writerow(header)
    for n, iid in enumerate(staff, 1):
        cid, sid = f"0020{n}", f"0010{n}"
        writer.writerow([sid, *student[1:]])
        classes.append([cid, f"Lesson {n}", iid, "Staff Name", "Mon", "16:00", "16:30", "Pool", "Active",
                        "2026 Fall/2027 Winter", "9/7/2026", "4/12/2027", "RSS", "0", "1"])
        links.append([sid, cid, iid, "", "", "active"])
    links.append(["00101", "00999", "00303", "", "Old", "archived"])
    files.update({STUDENTS_FILE: people.getvalue(), CLASSES_FILE: _csv_text(CLASSES_FILE, classes),
                  PAIRINGS_FILE: _csv_text(PAIRINGS_FILE, links), PAST_CLASSES_FILE: past_csv(*past_rows)})
    return make_bundle(version=4, files=files)


def blank(sid):
    empty = dict.fromkeys(past("", ""), "")
    return dict(empty, swimmer_id=sid, capture_status="blank")


def test_later_classes_and_staff_choices_are_removed():
    raw = export([
        past("4/6/2026", "6/29/2026", sid="00101"),
        past("4/6/2026", "12/14/2026", "00302", sid="00101", class_id="0078"),
        past("9/7/2026", "9/21/2026", "00303", sid="00101", class_id="0079", drop_reason="Transfer"),
        past("4/6/2026", "6/29/2026", sid="00102", enroll_date="9/14/2026"), blank("00103")])
    clean, staff, later = known_at_start(raw)
    files = {name: list(csv.DictReader(io.StringIO(text))) for name, text in json.loads(clean)["files"].items()}
    assert staff == {"00201": {"00301"}, "00202": {"00302"}, "00203": {"00303"}} and later == 2
    assert not any(r["instructor_id"] or r["Instructors"] for r in files[CLASSES_FILE])
    assert not any(r["instructor_id"] for r in files[PAIRINGS_FILE]) and len(files[PAIRINGS_FILE]) == 3
    kept = [(r["class_id"], r["drop_date"], r["drop_reason"]) for r in files[PAST_CLASSES_FILE]]
    # The class still running on the first day ends the day before. How it really ended stays hidden.
    assert kept == [("0077", "6/29/2026", "Class Archived"), ("0078", "09/06/2026", ""), ("", "", "")]


def test_a_slot_is_matched_again_and_compared_with_staff(tmp_path, monkeypatch):
    monkeypatch.setenv("AQUA_APP_DATA_DIR", str(tmp_path))
    raw = export([past("4/6/2026", "6/29/2026", "00302", sid="00101"), blank("00102"), blank("00103")])
    profiles = tmp_path / "pool.csv"
    profiles.write_text(pool(ALL, ALL, ALL, ALL), encoding="utf-8")
    rows, problems, counts = replay(raw, profiles, tmp_path)
    assert problems == [] and not counts["unexplained"] and len(rows) == 3
    by_id = {r["class_id"]: r for r in rows}
    first = by_id["00201"]
    assert (first["staff_instructor"], first["app_instructor"]) == ("00301", "00302")
    assert first["reason"] == REASONS["kept_recent"] and first["app_history"] == "most recent (13 lessons)"
    assert by_id["00202"]["reason"] == REASONS["needed_recent"]
    # Only the staff who taught the slot are in the pool, and the input never names them per booking.
    assert {r["app_instructor"] for r in rows} == {"00301", "00302", "00303"}
    job, = [p.parent for p in tmp_path.rglob("result.json")]
    classes = list(csv.DictReader(io.StringIO((job / "classes_eligible.csv").read_text())))
    assert not any(r["instructor_id"] for r in classes)
    # Size 1 in a version 4 export is private, so it can win a tie.
    assert {r["booking_type"] for r in classes} == {"private"}


def test_a_booking_nobody_is_recorded_as_qualified_for_is_shown_as_open(tmp_path, monkeypatch):
    monkeypatch.setenv("AQUA_APP_DATA_DIR", str(tmp_path))
    raw = json.loads(export([blank("00101")], staff=("00301",)))
    people = list(csv.reader(io.StringIO(raw["files"][STUDENTS_FILE], newline="")))
    people[1][people[0].index("Special Needs")] = "Needs support"
    people[1][people[0].index("Special Needs Capture Status")] = "captured"
    out = io.StringIO(newline="")
    csv.writer(out).writerows(people)
    raw["files"][STUDENTS_FILE] = out.getvalue()
    profiles = tmp_path / "pool.csv"
    profiles.write_text(pool((), ()), encoding="utf-8")
    (row,), problems, counts = replay(json.dumps(raw).encode(), profiles, tmp_path)
    assert (row["result"], row["reason"]) == ("Left open", REASONS["not_qualified"])
    assert problems == [] and counts["bookings_the_app_left_open"] == 1


def test_output_inside_the_repository_is_refused(tmp_path, monkeypatch, capsys):
    source = tmp_path / "export.json"
    source.write_bytes(export([blank("00101")]))
    inside = replay_slots.Path(replay_slots.__file__).parent / "private-output"
    monkeypatch.setattr("sys.argv", ["replay", "--bundle", str(source), "--profiles", str(source), "--output", str(inside)])
    with pytest.raises(SystemExit):
        replay_slots.main()
    assert "outside the repository" in capsys.readouterr().err and not inside.exists()
