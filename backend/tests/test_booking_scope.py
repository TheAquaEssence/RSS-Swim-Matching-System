"""Booking scope, purchased type, recurring weekdays and local time corrections."""

import csv
import io
import json
from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from backend import server
from backend.jackrabbit_bundle import CLASSES_FILE, PAIRINGS_FILE, STUDENTS_FILE
from backend.services.slot_selection import conflicts
from backend.tests.roster_support import _csv_text, _test_services
from backend.tests.test_slot_selection import POOL, generate, preview, roster, selection
from core.roster_scope import InputValidationError, validate_single_slot

FALL = ["Fall", "9/1/2026", "12/1/2026"]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "GENERATE_RATE_LIMIT_SECONDS", 0)
    return TestClient(server.create_app(_test_services(tmp_path)))


def edit(bundle, name, change):
    data = json.loads(bundle)
    rows = list(csv.reader(io.StringIO(data["files"][name], newline="")))
    change(rows)
    out = io.StringIO()
    csv.writer(out).writerows(rows)
    data["files"][name] = out.getvalue()
    return json.dumps(data)


def v3(bookings, *, extra_links=(), students=None):
    """Build a synthetic v3 bundle. Each booking overrides one class at a time."""
    from backend.tests.test_jackrabbit_evidence import active

    data = active()
    base_class = data["evidence"]["classes"][0]
    base_student = data["evidence"]["students"][0]
    base_student["disabilities"]["status"] = "blank"
    base_student["skills"]["records"] = [r for r in base_student["skills"]["records"] if r["level_label"] == "RSS 4"]
    base_student["skills"]["records_expected"] = 1
    header = list(csv.reader(io.StringIO(data["files"][STUDENTS_FILE])))[0]
    student_rows, class_rows, links, people, classes = [], [], [], [], []
    seen = set()
    for number, spec in enumerate(bookings, 201):
        cid = f"000{number}"
        days = spec.get("days", ["Monday"])
        start, end = spec.get("start", "16:00"), spec.get("end", "16:30")
        members = spec.get("members", [f"000{number - 100}"])
        item = deepcopy(base_class)
        size = spec.get("size", 1)
        item.update(class_id=cid, exported_instructor_ids=[])
        item["instructors"].update(status="blank", ids=[])
        item["size"].update(value=size, original=None if size is None else str(size),
                            status="blank" if size is None else "captured",
                            csv_value_origin="derived_from_class_name" if size is None else "class_list")
        listed = spec.get("listed", True)
        status = {} if listed else dict(status="blank", origin="derived_from_class_name", original=None)
        item["schedule"] = dict(
            days=dict(status="captured", reason="", value=days, origin="class_list", original=", ".join(days)),
            start_time={**dict(status="captured", reason="", value=start, origin="class_list", original=start), **status},
            end_time=dict(status="captured", reason="", value=end, origin="class_list", original=end),
            same_time_each_day=spec.get("same", True if len(days) == 1 else None), meetings=[],
        )
        if len(days) == 1:
            item["schedule"]["meetings"] = [dict(weekday=days[0], start_time=start, end_time=end, verified=listed)]
        capture = spec.get("roster", "complete" if members else "empty")
        item["roster"] = dict(status=capture, reason="", student_ids=members if capture in ("complete", "empty") else None,
                              enrollment_records=len(members) if capture in ("complete", "empty") else None)
        classes.append(item)
        name = spec.get("name", "RSS 4 class")
        class_rows.append([cid, name, "", "", ", ".join(d[:3] for d in days), start, end, "Pool", "Active", "Term A",
                           "09/01/2026", "12/18/2026", spec.get("category", "RSS"), "1", "" if size is None else str(size)])
        links.extend([sid, cid, "", name, "Term A", "active"] for sid in members)
        for sid in [*members, *spec.get("waiting", [])]:
            if sid in seen:
                continue
            seen.add(sid)
            person = deepcopy(base_student)
            person["student_id"] = sid
            person["skills"]["records"][0].update(class_id=cid)
            people.append(person)
            row = dict.fromkeys(header, "")
            row.update({"Student ID": sid, "Student First Name": "Synthetic", "Student Last Name": sid,
                        "Status": "Active", "DOB": person["dob"]["original"], "Age": person["reported_age"]["original"],
                        "Current Classes": name, "Notes Capture Status": "blank",
                        "Special Needs Capture Status": "blank"})
            student_rows.append(list(row.values()))
    out = io.StringIO()
    csv.writer(out).writerows([header, *student_rows])
    data["files"].update({STUDENTS_FILE: out.getvalue(), CLASSES_FILE: _csv_text(CLASSES_FILE, class_rows),
                          PAIRINGS_FILE: _csv_text(PAIRINGS_FILE, [*links, *extra_links])})
    data["evidence"].update(students=people, classes=classes, retry=None)
    return json.dumps(data)


def report(client):
    return client.get("/api/weekly").json()


def adjust(client, **changes):
    current = report(client)
    return client.post(f"/api/weekly/{current['id']}/adjust", json=dict(version=current["version"], **changes))


def exported(client, kind="assignment", fmt="csv"):
    current = report(client)
    response = client.get(f"/api/weekly/{current['id']}/reports/{kind}.{fmt}", params=dict(version=current["version"]))
    assert response.status_code == 200, response.text
    return list(csv.DictReader(io.StringIO(response.text))) if fmt == "csv" else response.content


# 141 · Active enrollment scope


def test_links_outside_the_selection_are_counted_and_never_block(client):
    def links(rows):
        first = rows[1]
        rows += [["01000000", "09999", "", "", "", "active"], ["01000001", "09998", "", "", "", "withdrawn"],
                 ["01000001", "000001", "", "", "", "withdrawn"], first,
                 ["01000000", "09997", "", "", "Old", "archived"]]

    base, slots = preview(client, edit(roster([2]), PAIRINGS_FILE, links))
    summary = {item["code"]: item["count"] for item in report(client)["import_summary"]}
    assert summary == dict(other_classes=1, ended=1, archived=1, duplicates=1)
    assert slots[0]["membership"] == {"000000": ["01000000"], "000001": ["01000001"]}
    done = generate(client, base, selection(slots, [0]))
    assert done[0]["assigned_groups"] == 2


@pytest.mark.parametrize("problem", ["oversized", "shared", "status", "swimmer_id", "class_id"])
def test_unresolved_booking_stays_visible_while_others_match(client, problem):
    def links(rows):
        if problem == "oversized":
            rows += [["01000001", "000000", "", "", "", "active"], ["01000009", "000000", "", "", "", "active"]]
            rows.pop(2)
        elif problem == "shared":
            rows.append(["01000000", "000001", "", "", "", "active"])
        elif problem == "status":
            rows[1][5] = "pending"
        elif problem == "swimmer_id":
            rows[1][0] = "not-an-id"
        else:
            rows.append(["01000000", "", "", "Lesson 0", "", "active"])

    def names(rows):
        for i, row in enumerate(rows[1:]):
            row[1] = f"Lesson {i}"

    bundle = edit(edit(roster([3]), CLASSES_FILE, names), PAIRINGS_FILE, links)
    base, slots = preview(client, bundle)
    held = slots[0]["held_rosters"]
    assert set(held) == ({"000000", "000001"} if problem == "shared" else {"000000"})
    done = generate(client, base, selection(slots, [0]))[0]
    assert done["results"]["000002"]["instructor"]
    assert done["held"] == len(held)
    assert not done["results"]["000000"]["instructor"]
    assert "Held for review" in done["results"]["000000"]["reason"]
    rows = {r["class_id"]: r for r in exported(client)}
    assert rows["000000"]["status"] == "Held"
    assert len(rows) == done["bookings"]
    if problem == "oversized":
        kept = [rows["000000"][k] for k in ("swimmer_1_id", "swimmer_2_id", "additional_swimmer_ids")]
        assert kept == ["01000000", "01000001", "01000009"]
    assert exported(client, fmt="pdf").startswith(b"%PDF")


def test_failed_roster_needs_an_explicit_placement(client):
    bundle = v3([dict(name="RSS 4 Alpha", size=2),
                 dict(name="RSS 4 Beta", members=[], roster="failed", waiting=["00109", "00110"], size=2)])
    base, slots = preview(client, bundle)
    slot = slots[0]
    assert slot["held_rosters"]["000202"] == dict(ids=[], reason="roster failed")
    assert slot["suggestions"] == {"000202": ["00109", "00110"]}
    assert slot["bookings"] == 2
    done = generate(client, base, selection(slots, [0]))[0]
    assert done["assigned_groups"] == 1 and done["held"] == 1
    assert {r["class_id"]: r["status"] for r in exported(client)} == {"000201": "Assigned", "000202": "Held"}
    for wrong in (["00101"], ["109"], ["00109", "00110", "00101"], ["00109", "00109"]):
        assert adjust(client, placements={"000202": wrong}).status_code == 400
    assert report(client)["slots"][0]["results"]
    fixed = adjust(client, placements={"000202": ["00109", "00110"]})
    assert fixed.status_code == 200, fixed.text
    slots = fixed.json()["slots"]
    assert slots[0]["membership"]["000202"] == ["00109", "00110"]
    done = generate(client, "/api/weekly/" + fixed.json()["id"], selection(slots, [0]))[0]
    assert done["assigned_groups"] == 2
    assert "placement_confirmed" in [i["code"] for i in done["results"]["000202"]["issues"]]


def test_verified_empty_roster_is_not_a_missing_roster(client):
    bundle = v3([dict(), dict(members=[], size=0, waiting=["00150"], name="RSS 4 empty"),
                 dict(members=[], size=2, name="RSS 4 open")])
    _, slots = preview(client, bundle)
    assert slots[0]["bookings"] == 1 and not slots[0]["held_rosters"]
    summary = {i["code"]: i["count"] for i in report(client)["import_summary"]}
    assert summary == dict(empty_zero=1, empty=1)
    assert "000202" not in slots[0]["membership"]


# 142 · Purchased type


@pytest.mark.parametrize("size,members,label", [
    (1, 1, "Private"), (2, 1, "Semi-private"), (2, 2, "Semi-private"), (None, 1, "Unknown"),
    (None, 2, "Unknown"), (1, 2, "Unknown"),
])
def test_only_a_listed_size_sets_the_type(client, size, members, label):
    base, slots = preview(client, v3([dict(size=size, members=["00101", "00102"][:members], name="Private RSS 4 1:1")]))
    done = generate(client, base, selection(slots, [0]))[0]
    assert done["assigned_groups"] == 1
    codes = [i["code"] for i in done["results"]["000201"]["issues"] if i["level"] == "suggested"]
    assert ("booking_type_unknown" in codes) == (label == "Unknown")
    assert exported(client)[0]["booking_type"] == label
    assert exported(client, fmt="pdf").startswith(b"%PDF")


@pytest.mark.parametrize("size,counts,winner", [
    (1, (10, 10), "000201"), (None, (10, 10), None), (1, (10, 15), "000202"), (2, (10, 9), "000201"),
])
def test_verified_private_breaks_only_a_history_tie(client, size, counts, winner):
    bundle = v3([dict(size=size), dict(size=2)])
    history = "swimmer_id,instructor_id,session,num_sessions\n" + "".join(
        f"00{sid},00300,Past,{count}\n" for sid, count in zip(("0101", "0102"), counts, strict=True))
    response = client.post("/api/weekly/preview", data=dict(mode="shared", choice="reassign", profileSource="file",
                                                            history_source="csv"),
                           files=dict(bundle=("b.json", bundle), profiles=("p.csv", "\n".join(POOL.splitlines()[:2]) + "\n"),
                                      history=("h.csv", history)))
    assert response.status_code == 200, response.text
    slots = response.json()["slots"]
    done = generate(client, "/api/weekly/" + response.json()["id"], selection(slots, [0]))[0]
    chosen, = [cid for cid, b in done["results"].items() if b["instructor"]]
    if winner:
        assert chosen == winner
    else:
        assert done["score_summary"]["shortage"]["affected"] in (["000201", "000202"], ["000202", "000201"])


# 143 · Program labels, weekdays and durations


def test_semester_categories_qualify_without_title_or_staff_confirmation(client):
    _, slots = preview(client, v3([
        dict(category="RSS spring 26/winter 27", name="Beginner"),
        dict(category="Pool A Ready Set Swim Private", name="Private lesson"),
    ]))
    slot, = slots
    assert slot["status"] == "unprocessed" and slot["bookings"] == 2


def test_program_reviews_are_individual_and_scoped_to_this_import(client):
    bundle = v3([dict(category="RSS", name="Beginner"), dict(category="", name="RSS 5 Saturday"),
                 dict(category="Water Fitness", name="RSS 3 Monday"), dict(category="", name="Beginner"),
                 dict(category="Water Fitness", name="Aqua aerobics"), dict(size=6)])
    _, slots = preview(client, bundle)
    assert next(s for s in slots if s["status"] == "unprocessed")["bookings"] == 2
    problems = {s["problem"]: s for s in slots if "problem" in s}
    assert set(problems) == {"category", "conflict", "lesson", "capacity"}
    assert problems["conflict"]["category"] == "Water Fitness"
    assert problems["conflict"]["status"] == problems["lesson"]["status"] == "blocked"
    assert problems["capacity"]["status"] == problems["category"]["status"] == "unsupported"
    for excluded in ("category", "capacity"):
        cid, = problems[excluded]["names"]
        assert adjust(client, lessons=[cid]).status_code == 400
    assert adjust(client, lessons=[problems["conflict"]["lesson"]]).status_code == 200
    changed = report(client)
    assert next(s for s in changed["slots"] if s["status"] == "unprocessed")["bookings"] == 3
    assert any(s.get("problem") == "lesson" for s in changed["slots"])
    _, fresh = preview(client, bundle)
    assert any(s.get("problem") == "conflict" for s in fresh)


def test_only_eligible_rss_bookings_reach_the_solver(client):
    base, slots = preview(client, v3([
        dict(category="", name="Ready Set Swim Saturday"),
        dict(category="Water Fitness", name="Water Fitness"),
        dict(category="Water Fitness", name="RSS Saturday"),
        dict(category="", name="Beginner"),
    ]))
    selected = [s["index"] for s in slots if s["status"] == "unprocessed"]
    done = generate(client, base, selection(slots, selected))
    assert {cid for slot in done for cid in slot.get("results", {})} == {"000201"}
    reasons = {row["class_id"]: row["reason"] for row in exported(client, "unassigned")}
    assert "different program" in reasons["000202"]
    assert "CAT 1 disagrees" in reasons["000203"]
    assert "CAT 1 is blank" in reasons["000204"]
    assert sum(s["assigned_groups"] for s in done) == 1


def test_confirming_missing_program_keeps_schedule_checks(client):
    _, slots = preview(client, v3([dict(category="", name="Beginner", listed=False)]))
    assert adjust(client, lessons=[slots[0]["lesson"]]).status_code == 200
    assert report(client)["slots"][0]["problem"] == "time"


def test_solver_boundary_needs_one_common_weekday():
    def row(cid, day):
        return dict(class_id=cid, day_of_week=day, start_time="16:00", end_time="16:30")

    validate_single_slot([row("1", "Mon, Wed"), row("2", "Monday")])
    with pytest.raises(InputValidationError):
        validate_single_slot([row("1", "Mon, Wed"), row("2", "Monday"), row("3", "Wed")])


def test_recurring_booking_matches_once_for_every_day(client):
    bundle = v3([dict(days=["Monday", "Wednesday"]), dict()])
    base, slots = preview(client, bundle)
    blocked = next(s for s in slots if s["status"] == "blocked")
    assert "every listed weekday" in blocked["messages"][0]
    assert adjust(client, times={"000201": dict(days=["Monday", "Wednesday"], start="16:00")}).status_code == 200
    slot, = report(client)["slots"]
    assert slot["weekdays"] == ["Monday", "Wednesday"] and slot["bookings"] == 2
    done = generate(client, "/api/weekly/" + report(client)["id"], selection([slot], [0]))[0]
    staff = [b["instructor"] for b in done["results"].values()]
    assert all(staff) and len(set(staff)) == 2
    issue, = [i for i in done["results"]["000201"]["issues"] if i["code"] == "recurring_days"]
    assert issue["level"] == "info"
    days = {r["class_id"]: r["weekday"] for r in exported(client)}
    assert days == {"000201": "Monday, Wednesday", "000202": "Monday"}


def test_disjoint_days_stay_separate_and_conflicts_check_every_day(client):
    both = ["Monday", "Wednesday"]
    bundle = v3([dict(days=both), dict(), dict(days=["Wednesday"]), dict(days=["Friday"])])
    preview(client, bundle)
    assert adjust(client, times={"000201": dict(days=both, start="16:00")}).status_code == 200
    slots = report(client)["slots"]
    assert sorted((s["weekday"], len(s["overlaps"])) for s in slots) == [
        ("Friday", 0), ("Monday", 1), ("Monday, Wednesday", 2), ("Wednesday", 1)]
    assert all(s["bookings"] == 1 for s in slots)


def test_provisional_time_needs_a_fresh_acknowledgement(client):
    bundle = v3([dict(start="16:00", end="16:45"), dict(start="16:30", end="17:00")])
    base, slots = preview(client, bundle)
    first = slots[0]
    entry = first["schedules"]["000201"]
    assert entry["source"] == dict(days="Monday", start="16:00", end="16:45")
    assert entry["applied"] == dict(days=["Monday"], start="16:00", end="16:30")
    assert not first["overlaps"]
    generate(client, base, selection(slots, [0, 1]))

    def act(action, index, **options):
        current = report(client)
        ids = list(current["slots"][index]["results"])
        plan = client.post(f"/api/weekly/{current['id']}/review", json=dict(
            version=current["version"], action=action, scope={str(index): ids}, **options))
        assert plan.status_code == 200, plan.text
        if not plan.json()["eligible"]:
            return plan.json()
        done = client.post(f"/api/weekly/{current['id']}/confirm", json=dict(token=plan.json()["token"], apply=True))
        assert done.status_code == 200, done.text
        return done.json()

    assert act("finalize", 0)["excluded"][0]["reason"] == "Acknowledge required concerns"
    assert act("finalize", 1)["slots"][1]["finalized"]
    act("acknowledge", 0, issue="time_adjusted")
    # Moving the first class over the finalized one leaves it blocked by selection, not rewritten.
    changed = adjust(client, times={"000201": dict(days=["Monday"], start="16:05")})
    assert changed.status_code == 200, changed.text
    slots = changed.json()["slots"]
    assert not slots[0].get("results") and slots[1]["finalized"]
    assert slots[0]["overlaps"] == [1]
    base = "/api/weekly/" + changed.json()["id"]
    assert client.post(base + "/choices", json=selection(slots, [0])).status_code == 400
    changed = adjust(client, times={"000201": dict(days=["Monday"], start="15:30")})
    slots = changed.json()["slots"]
    done = generate(client, "/api/weekly/" + changed.json()["id"], selection(slots, [0]))
    issue, = [i for i in done[0]["results"]["000201"]["issues"] if i["code"] == "time_adjusted"]
    assert not issue["acknowledged"] and "15:30–16:00" in issue["text"]
    assert done[1]["finalized"]


def test_adjustment_cannot_alter_a_finalized_slot(client):
    base, slots = preview(client, v3([dict()]))
    done = generate(client, base, selection(slots, [0]))
    current = report(client)
    plan = client.post(base + "/review", json=dict(version=current["version"], action="finalize",
                                                   scope={"0": list(done[0]["results"])})).json()
    assert client.post(base + "/confirm", json=dict(token=plan["token"], apply=True)).status_code == 200
    refused = adjust(client, times={"000201": dict(days=["Friday"], start="16:00")})
    assert refused.status_code == 400 and "finalized" in refused.json()["error"]
    assert report(client)["slots"][0]["finalized"]
    assert adjust(client, times={"000201": dict(days=["Friday"], start="25:00")}).status_code == 400


@pytest.mark.parametrize("spec", [
    dict(start="16:10", end="16:55"), dict(listed=False), dict(days=["Monday", "Tuesday"], same=False),
])
def test_unsupported_times_wait_for_confirmation(client, spec):
    _, slots = preview(client, v3([spec, dict(start="16:30", end="17:00")]))
    blocked = next(s for s in slots if s["status"] == "blocked")
    assert blocked["schedules"]["000201"]["problem"]
    assert blocked["bookings"] == 1
    assert "000201" in {r["class_id"] for r in exported(client)}


def test_touching_ranges_do_not_conflict():
    def slot(start, end, days=("Monday",)):
        return dict(weekday=days[0], weekdays=list(days), start=start, end=end, date="2026-09-07", through="2026-12-01")

    assert not conflicts(slot("16:00", "16:30"), slot("16:30", "17:00"))
    assert conflicts(slot("16:00", "16:30", ("Monday", "Friday")), slot("16:15", "16:45", ("Friday",)))
    assert not conflicts(slot("16:00", "16:30"), slot("16:15", "16:45", ("Friday",)))


def test_windows_must_share_an_actual_lesson_day_to_conflict():
    early = dict(weekdays=["Monday"], start="16:00", end="16:30", date="2026-09-07", through="2026-09-13")
    later = dict(early, weekdays=["Friday", "Monday"], date="2026-09-11", through="2026-10-01")
    assert not conflicts(early, later)
    assert conflicts(dict(early, through="2026-09-14"), later)


def test_recurring_confirmation_checks_duration_against_confirmed_neighbors(client):
    days = ["Monday", "Wednesday"]
    preview(client, v3([dict(days=days, start="07:00", end="19:00"),
                        dict(days=days, start="07:30", end="08:00"),
                        dict(days=days, same=False)]))
    assert adjust(client, uniform=["000203"]).status_code == 400
    assert adjust(client, uniform=["000201"]).status_code == 200
    assert all(s["status"] == "blocked" for s in report(client)["slots"])
    assert adjust(client, uniform=["000202"]).status_code == 200
    slots = report(client)["slots"]
    assert sum(s["status"] == "blocked" for s in slots) == 1
    warnings = report(client)["warnings"]
    assert not any("000201" in w and "schedule" in w for w in warnings)
    assert any("000203" in w and "schedule" in w for w in warnings)
    first = next(s for s in slots if "000201" in s["schedules"])
    entry = first["schedules"]["000201"]
    assert entry["source"]["end"] == "19:00" and "720 minutes" in entry["reason"]
    assert entry["applied"] == dict(days=days, start="07:00", end="07:30")
    assert adjust(client, times={"000202": dict(days=["Friday"], start="07:30")}).status_code == 200
    assert next(s for s in report(client)["slots"] if "000201" in s["schedules"])["status"] == "blocked"
    assert adjust(client, times={"000202": dict(days=days, start="07:30")}).status_code == 200
    assert next(s for s in report(client)["slots"] if "000201" in s["schedules"])["status"] == "unprocessed"
