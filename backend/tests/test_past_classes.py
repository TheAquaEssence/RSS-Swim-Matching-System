"""Dated past classes from an export count as estimated lessons in both workflows."""

import csv
import io
import json
from datetime import date

import pytest

from backend import db
from backend.history_reduction import AMBIGUOUS, SHARED, UNDATED, history_csv, reduce_database_history
from backend.jackrabbit_bundle import PAIRINGS_FILE, PAST_CLASS_HEADERS, PAST_CLASSES_FILE, STUDENTS_FILE
from backend.past_classes import merge_past_classes
from backend.services.run_history import apply_edits
from backend.tests.roster_support import _post_bundle, make_bundle, ready_run
from backend.tests.test_booking_scope import adjust, client, report  # noqa: F401
from backend.tests.test_history_runs import A, B, evidence, finish, only, rows_of, start
from backend.tests.test_review_actions import apply, propose
from backend.tests.test_slot_selection import POOL, generate, roster, selection
from solvers.python_cpsat.engine.claim_plan import ContinuityPlan, rank_component

ALICE, BOB = "00301", "00302"
JANUARY = date(2027, 1, 4)


def past(first, last, iid=ALICE, term="2026 Spring", *, sid=A, **changes):
    """One Monday class. The swimmer stayed for all of it unless told otherwise."""
    row = dict(swimmer_id=sid, capture_status="captured", class_id="0077", class_name="Lesson", session=term,
               instructor_ids=iid, instructor_status="captured" if iid else "failed", enroll_date=first,
               drop_date=last, drop_reason="Class Archived", class_start_date=first, class_end_date=last,
               days="M", class_time="4:00pm - 4:30pm")
    return {**row, **changes}


def past_csv(*rows):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, PAST_CLASS_HEADERS, restval="", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def reduce(*rows, history="", edits=(), first=JANUARY, sid=A):
    text, notes = merge_past_classes(history or history_csv([]), past_csv(*rows))
    details: dict = {}
    claims, reviews = reduce_database_history(apply_edits(text, edits), details=details, starts={sid: first})
    claim = next((r for r in csv.DictReader(io.StringIO(claims)) if r["swimmer_id"] == sid), None)
    return (claim["instructor_id"], int(claim["num_sessions"])) if claim else None, details, reviews, notes


SPRING = ("4/6/2026", "6/29/2026")  # 13 Mondays
FALL = ("9/7/2026", "12/14/2026")  # 15 Mondays
FALL_TERM = "2026 Fall/2027 Winter"


@pytest.mark.parametrize(("changes", "lessons"), [
    ({}, 13),
    (dict(enroll_date="4/7/2026"), 12),  # joined a day after the first class
    (dict(drop_date="4/20/2026", drop_reason="Transfer"), 3),
    (dict(days="MTuWThF"), 61),
    (dict(days="Sa"), 12),
    (dict(drop_date=""), 13),  # the class end still dates it
])
def test_lessons_are_the_class_days_between_joining_and_leaving(changes, lessons):
    claim, details, reviews, notes = reduce(past(*SPRING, **changes))
    assert claim == (ALICE, lessons) and details[A]["counts"] == {"estimated": lessons}
    assert not reviews and not notes


def test_leaving_before_the_first_lesson_is_not_teaching():
    assert reduce(past(*SPRING, drop_date="4/1/2026"))[:2] == (None, {})


def test_repeated_enrollment_in_one_class_never_counts_a_lesson_twice():
    whole = past(*SPRING)
    assert reduce(whole, past(*SPRING, enroll_date="5/4/2026"))[0] == (ALICE, 13)
    left = past(*SPRING, drop_date="4/20/2026")
    assert reduce(left, past(*SPRING, enroll_date="6/1/2026"))[0] == (ALICE, 3 + 5)


@pytest.mark.parametrize("row", [
    past("7/6/2026", "8/24/2026", BOB, "2026 Summer July Mondays"),
    past(*FALL, BOB, FALL_TERM, drop_reason="Admin Error"),
    past(*FALL, BOB, FALL_TERM, drop_reason="No-Show"),
])
def test_summer_admin_errors_and_no_shows_are_ignored(row):
    claim, details, reviews, notes = reduce(past(*SPRING), row)
    assert claim == (ALICE, 13) and details[A]["familiar"] == [ALICE] and not reviews and not notes
    # On their own they leave the swimmer new, even when the archive also links them.
    link = f"swimmer_id,instructor_id,session,class_id,history_version,evidence\n{A},{BOB},{row['session']},9,1,enrollment\n"
    assert reduce(row, history=link) == (None, {}, {}, [])


@pytest.mark.parametrize(("row", "word"), [
    (past(*FALL, BOB, "2026 Spring Break"), "term"), (past(*FALL, BOB, ""), "term"),
    (past(*FALL, "", FALL_TERM), "instructor"),
    (dict(swimmer_id=A, capture_status="failed"), "could not be read"),
])
def test_what_cannot_be_used_is_reported_and_left_out(row, word):
    claim, details, _, notes = reduce(row)
    assert claim is None and not details
    assert len(notes) == 1 and word in notes[0] and A in notes[0]


@pytest.mark.parametrize("term", [
    "2026 Fall/2027 Winter", "2022/2023 Fall/Winter", "2019-2020 Fall/Winter", "2019-Spring", "2022 Winter ER"])
def test_every_regular_term_label_counts(term):
    assert reduce(past(*SPRING, term=term))[0] == (ALICE, 13)


def test_the_most_recent_instructor_is_protected_and_a_return_starts_again():
    alice = past("9/8/2025", "3/30/2026", term="2025 Fall/2026 Winter")
    bob = past(*SPRING, BOB)
    claim, details, _, _ = reduce(alice, bob)
    assert claim == (BOB, 13) and details[A]["familiar"] == [ALICE, BOB]
    assert reduce(alice, bob, past(*FALL, term=FALL_TERM))[0] == (ALICE, 15)
    # Without the change, a summer apart still continues one relationship.
    assert reduce(past(*SPRING), past(*FALL, term=FALL_TERM))[0] == (ALICE, 28)
    # A second weekly class with someone else is not a change of instructor.
    side = past("9/7/2026", "10/5/2026", BOB, FALL_TERM, class_id="0088")
    assert reduce(past(*SPRING), side, past(*FALL, term=FALL_TERM))[0] == (ALICE, 28)


def test_protection_lasts_twelve_months_from_the_last_class():
    row = past(*SPRING)
    assert reduce(row, first=date(2027, 6, 29))[0] == (ALICE, 13)
    claim, details, reviews, _ = reduce(row, first=date(2027, 6, 30))
    assert claim is None and not reviews
    # The same instructor is then a backup.
    assert details[A] == {"familiar": [ALICE], "backups": {ALICE: {"counts": {"estimated": 13}, "last": "2026-06-29"}}}
    # A longer gap between classes also starts a new count.
    old = past("9/9/2024", "3/31/2025", term="2024 Fall/2025 Winter")
    assert reduce(old, row)[0] == (ALICE, 13)


def test_two_instructors_finishing_together_protect_nobody():
    claim, _, reviews, _ = reduce(past(*SPRING), past(*SPRING, BOB, class_id="0088"))
    assert claim is None and reviews == {A: AMBIGUOUS}


def test_a_shared_class_gives_no_credit_until_staff_confirm():
    shared = past(*FALL, f"{ALICE} {BOB}", FALL_TERM)
    claim, details, reviews, _ = reduce(shared)
    assert claim is None and details[A] == {"familiar": []} and reviews == {A: SHARED}
    assert reduce(past(*SPRING), shared)[2] == {A: SHARED}
    # A newer class with one instructor already settles who taught last.
    later = past("12/21/2026", "12/28/2026", term=FALL_TERM, class_id="0088")
    assert reduce(shared, later)[0] == (ALICE, 2) and not reduce(shared, later)[2]
    confirm = dict(swimmer_id=A, instructor_id=BOB, session=FALL_TERM, action="count", count="14")
    claim, details, reviews, _ = reduce(past(*SPRING), shared, edits=[confirm])
    assert claim == (BOB, 14) and details[A]["counts"] == {"reported": 14} and not reviews


def test_missing_dates_leave_an_instructor_familiar_but_unprotected():
    claim, details, reviews, _ = reduce(past(*SPRING), past("", "", BOB, FALL_TERM))
    assert claim == (ALICE, 13) and details[A]["familiar"] == [ALICE, BOB] and reviews == {A: UNDATED}


def test_a_confirmed_count_replaces_the_estimate():
    saved = f"swimmer_id,instructor_id,session,num_sessions\n{A},{ALICE},2026 Spring,9\n"
    claim, details, _, _ = reduce(past(*SPRING), history=saved)
    assert claim == (ALICE, 9) and details[A]["counts"] == {"reported": 9}
    claim, details, _, _ = reduce(past(*SPRING), past(*FALL, term=FALL_TERM), history=saved)
    assert claim == (ALICE, 24) and details[A]["counts"] == {"estimated": 24}


def test_merging_again_replaces_only_the_swimmers_read():
    first, _ = merge_past_classes(history_csv([]), past_csv(past(*SPRING), past(*SPRING, sid=B)))
    again, _ = merge_past_classes(first, past_csv(past(*SPRING), past(*SPRING, sid=B)))
    assert again == first
    later, _ = merge_past_classes(first, past_csv(
        past(*FALL, BOB, FALL_TERM), dict(swimmer_id=B, capture_status="failed")))
    rows = {(r["swimmer_id"], r["instructor_id"]) for r in csv.DictReader(io.StringIO(later))}
    assert rows == {(A, BOB), (B, ALICE)}


def test_an_estimate_competes_with_a_confirmed_count():
    plan = ContinuityPlan(counts={A: {"estimated": 13}, B: {"reported": 20}},
                          members={("1", ALICE): [A], ("2", ALICE): [B]})
    rank_component(plan, set(plan.members))
    assert plan.ranks["2", ALICE] > plan.ranks["1", ALICE] and set(plan.measures.values()) == {"estimated"}
    plan.counts[A] = {"actual": 13}
    rank_component(plan, set(plan.members))
    assert not plan.ranks


def v4(bundle, *rows):
    """Turn a version 2 test bundle into version 4 with these past classes."""
    data = json.loads(bundle)
    data["format_version"] = 4
    header, *students = csv.reader(io.StringIO(data["files"][STUDENTS_FILE], newline=""))
    out = io.StringIO(newline="")
    csv.writer(out).writerows([[*header, "Disabilities Capture Status"], *([*row, "blank"] for row in students)])
    data["files"][STUDENTS_FILE] = out.getvalue()
    data["files"][PAST_CLASSES_FILE] = past_csv(*rows)
    return json.dumps(data)


OLD_FALL = ("9/8/2025", "3/30/2026")
OLD_TERM = "2025 Fall/2026 Winter"


def test_slot_import_matches_the_previous_instructor_without_typed_counts(client):  # noqa: F811
    before = db.load_historical_pairings_csv()
    bundle = v4(roster([1, 1]), past(*OLD_FALL, BOB, OLD_TERM),
                past(*OLD_FALL, f"{ALICE} {BOB}", OLD_TERM, sid=B))
    current = start(client, bundle)
    assert current["history_summary"]["covered"] == 1
    rows = rows_of(client)
    assert rows[A, BOB, OLD_TERM]["state"] == "counted" and "estimated" in rows[A, BOB, OLD_TERM]["evidence"]
    assert rows[B, BOB, OLD_TERM]["evidence"] == "past class with several instructors"
    # Staff settle who taught the shared class, and the estimate for the other swimmer stays.
    count = dict(swimmer_id=B, instructor_id=BOB, session=OLD_TERM, action="count", count="20")
    assert adjust(client, history=[count]).status_code == 200
    for slot, counts in zip(finish(client, report(client), [0, 1]), ({"estimated": 30}, {"reported": 20}), strict=True):
        booking = only(slot)
        assert (booking["origin"], booking["instructor"]) == ("continuity", BOB)
        assert next(iter(booking["history"].values()))["counts"] == counts
    assert "30 estimated lessons" in only(report(client)["slots"][0])["reason"]
    assert db.load_historical_pairings_csv() == before
    # Choosing no history leaves past classes out too.
    slot = finish(client, start(client, bundle, history_source="none"), [0])[0]
    assert only(slot)["origin"] != "continuity"


def test_an_open_booking_offers_a_swap_that_staff_can_preview_and_apply(client):  # noqa: F811
    bundle = json.loads(roster([2]))
    header, first, second = csv.reader(io.StringIO(bundle["files"][STUDENTS_FILE], newline=""))
    second[header.index("Special Needs")] = "Synthetic need"
    second[header.index("Special Needs Capture Status")] = "captured"
    out = io.StringIO(newline="")
    csv.writer(out).writerows([header, first, second])
    bundle["files"][STUDENTS_FILE] = out.getvalue()
    header, *coaches = POOL.splitlines()
    # Only Bob can teach the second swimmer, and he is the first swimmer's most recent instructor.
    pool = "\n".join([header, coaches[1][:-1] + "0", coaches[2]]) + "\n"
    current = client.post("/api/weekly/preview", data=dict(mode="shared", choice="reassign"), files={
        "bundle": ("test.json", v4(json.dumps(bundle), past(*OLD_FALL, BOB, OLD_TERM))),
        "profiles": ("pool.csv", pool)}).json()
    base = "/api/weekly/" + current["id"]
    kept = generate(client, base, selection(current["slots"], [0]))
    returning, waiting = (kept[0]["results"][cid] for cid in ("000000", "000001"))
    assert (returning["origin"], returning["instructor"]) == ("continuity", BOB) and not returning["swap"]
    assert not waiting["instructor"] and "swap" in waiting["reason"].lower()
    swap = waiting["swap"]
    assert (swap["instructor_id"], swap["class_id"], swap["replacement_id"]) == (BOB, "000000", ALICE)
    plan = propose(client, base, "manual", {"0": ["000001"]}, instructor=swap["instructor_id"])
    assert apply(client, base, plan, False) == kept
    plan = propose(client, base, "manual", {"0": ["000001"]}, instructor=swap["instructor_id"])
    moved, = apply(client, base, plan)
    assert {cid: b["instructor"] for cid, b in moved["results"].items()} == {"000000": ALICE, "000001": BOB}
    assert moved["results"]["000001"]["lock"] == "Manual choice"
    # Staff still see that the returning swimmer lost their instructor.
    assert "continuity" in {i["code"] for i in moved["results"]["000000"]["issues"]}


def test_single_run_reads_the_past_classes_of_its_own_roster(tmp_path, monkeypatch):
    services, api, files = ready_run(tmp_path, monkeypatch)
    header, *students = csv.reader(io.StringIO(files[STUDENTS_FILE], newline=""))
    out = io.StringIO(newline="")
    csv.writer(out).writerows([[*header, "Notes Capture Status", "Special Needs Capture Status"],
                               *([*row, "captured" if row[-2].strip() else "blank", "captured"] for row in students)])
    bundle = json.loads(make_bundle(version=2, files={**files, STUDENTS_FILE: out.getvalue(),
                                                      PAIRINGS_FILE: files[PAIRINGS_FILE]}))
    row = past(*OLD_FALL, BOB, OLD_TERM, sid="00101")
    imported = _post_bundle(api, v4(json.dumps(bundle), row, dict(swimmer_id="00102", capture_status="failed")).encode())
    assert imported.status_code == 200, imported.text
    assert any("could not be read" in w and "00102" in w for w in imported.json()["warnings"])

    listed = api.post("/api/history/relationships", json={"history_source": "database"}).json()
    assert [r["evidence"] for r in listed["rows"] if r["state"] == "counted"] == [
        "about 30 lessons, estimated from past classes"]

    def run(**body):
        result = api.post("/api/generate", json={"assignment_choice": "reassign", **body})
        assert result.status_code == 200, result.text
        return result.json()

    done = run()
    assert evidence(services)["00101"] == {"estimated": 30}
    match, = done["matches"]
    assert (match["match_type"], str(match["instructor_id"])) == ("continuity", BOB)
    assert any("could not be read" in w for w in done["warnings"])
    assert "past_classes" not in services.state.settings["last_selected_files"]
    assert not any((run(history_source="none") and evidence(services)).values())
