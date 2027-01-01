"""Operator generation must keep synthetic bookings intact or explain the correction."""

import csv

import pytest
from fastapi.testclient import TestClient

from backend import server
from backend.tests.roster_support import _test_services


SLOT = "class_id,day_of_week,start_time,end_time,instructor_id"
HEADER = SLOT + ",swimmer_1_id,swimmer_2_id\n"
PAIR = "001,Mon,09:00,09:30,,011,012\n"
SINGLE = "002,Mon,09:00,09:30,,013,\n"
COACH = "031,Sample,Coach,1,2,1,2,0,0,0\n"


def dated(sid, iid, lessons):
    """A past class with reliable dates, which protects its instructor."""
    return f"{sid},{iid},A,{lessons},1,estimated,2026-01-05/2026-06-29,regular\n"


def generate(tmp_path, classes=HEADER + PAIR, *, level="5", age="10", needs="0",
             notes="", choice="reassign", history="", first_age="8", first_notes="",
             third_needs="0", coaches=COACH):
    services = _test_services(tmp_path)
    files = {
        "classes": classes,
        "swimmers": (
            "swimmer_id,first_name,last_name,age,skill_level,has_special_needs,notes,swimmer_type_id\n"
            f"011,First,Sample,{first_age},4,0,{first_notes},1\n"
            f"012,Second,Sample,{age},{level},{needs},{notes},1\n"
            f"013,Third,Sample,8,4,{third_needs},,1\n"
        ),
        "instructors": (
            "instructor_id,first_name,last_name,primary_color_id,secondary_color_id,"
            "primary_style_id,secondary_style_id,can_teach_babies,can_teach_adults,can_teach_adapted\n"
            + coaches
        ),
        "historical_pairings": "swimmer_id,instructor_id,session,num_sessions,history_version,evidence,slot_start,role\n"
                               + history,
    }
    for key, text in files.items():
        path = tmp_path / f"{key}.csv"
        path.write_text(text, encoding="utf-8")
        services.state.settings["last_selected_files"][key] = str(path)
    client = TestClient(server.create_app(services))
    return client.post("/api/generate", json={"assignment_choice": choice})


@pytest.mark.parametrize(("classes", "reason"), [
    (SLOT + "\n001,Mon,09:00,09:30,\n", "swimmer_1_id"),
    (HEADER + PAIR.replace("011,", ","), "swimmer_1_id"),
    (HEADER.replace("id\n", "id,swimmer_3_id\n") + PAIR.rstrip() + ",013\n", "two"),
    (HEADER + PAIR + SINGLE.replace("013", "012"), "membership"),
    (HEADER + PAIR + SINGLE.replace("09:00,09:30", "10:00,10:30"), "Multiple time slots"),
    (HEADER + PAIR.replace("012", "bad-id"), "swimmer_2_id"),
], ids=["legacy", "second-only", "oversize", "conflict", "mixed", "invalid-id"])
def test_structure(tmp_path, classes, reason):
    response = generate(tmp_path, classes)
    assert response.status_code == 400
    body = response.json()
    assert body.get("error_kind") == "invalid_input"
    assert body["ok"] is False and reason in body["error"]
    assert not list(tmp_path.glob("jobs/*/classes_filled.csv"))


def test_fixed_pair_accepts_both_gaps_at_the_limit(tmp_path):
    response = generate(tmp_path, level="5", age="10")
    assert response.status_code == 200
    match, = response.json()["matches"]
    assert [match[key] for key in ("class_id", "swimmer_1_id", "swimmer_2_id")] == ["001", "011", "012"]


@pytest.mark.parametrize("level", ["", "6", "12", "unknown", "0", "13", "private-marker"])
def test_fixed_pair_ignores_missing_or_different_levels(tmp_path, level):
    response = generate(tmp_path, level=level)
    assert response.status_code == 200, response.text
    match, = response.json()["matches"]
    assert (match["swimmer_1_id"], match["swimmer_2_id"]) == ("011", "012")


@pytest.mark.parametrize("choice", ["keep", "reassign"])
def test_notes_leave_every_outcome_identical(tmp_path, choice):
    """Counts, preferences, exclusions and stored text are all outside matching."""
    bodies = []
    for index, note in enumerate(("", "3", "prefer Sample Coach", "never Sample Coach", "avoid sample coach")):
        folder = tmp_path / str(index)
        folder.mkdir()
        roster = HEADER + (PAIR.replace(",,", ",031,") if choice == "keep" else PAIR)
        response = generate(folder, roster, choice=choice, notes=note, first_notes=note,
                            history="011,031,Past,2,1,reported,,\n012,031,Past,2,1,reported,,\n")
        assert response.status_code == 200, response.text
        body = response.json()
        assert note == "" or note == "3" or note not in response.text
        bodies.append({key: body.get(key) for key in ("matches", "unassigned", "unassigned_groups", "warnings", "summary")})
    assert bodies[0]["matches"][0]["instructor_id"] == "031"
    assert all(body == bodies[0] for body in bodies)


def _explained_group(response, class_id, ids, code):
    assert response.status_code == 200
    result = response.json()
    assert result["ok"] is True
    group, = result["unassigned_groups"]
    assert group["class_id"] == class_id and group["ids"] == ids
    assert group.get("reason_code") == code
    assert group["reason"]
    booked_rows = [row for row in result["unassigned"] if row.get("class_id") == class_id]
    assert [row["swimmer_id"] for row in booked_rows] == ids
    # Only a swimmer with no registered class may be listed outside the booking.
    for row in result["unassigned"]:
        if row.get("class_id") != class_id:
            assert not row.get("class_id")
            assert row["missing_information"] == {row["swimmer_id"]: ["registered_class"]}
    matched = {m[key] for m in result["matches"] for key in ("swimmer_id", "swimmer_1_id", "swimmer_2_id") if m.get(key)}
    assert matched.isdisjoint(row["swimmer_id"] for row in result["unassigned"])
    for row in booked_rows:
        for key in ("class_id", "reason_code", "reason", "reason_details"):
            assert row[key] == group[key]
    return group


def test_unassigned_capacity_when_all_usable_instructors_are_occupied(tmp_path):
    response = generate(
        tmp_path, HEADER + PAIR + SINGLE,
        coaches=COACH,
    )
    group = _explained_group(response, "002", ["013"], "capacity_shortage")
    assert group["reason"] == "All usable instructors are assigned to other bookings."
    assert "missing_required_information" not in group["flag_codes"]


def test_unknown_permission_only_limits_bookings_that_need_it(tmp_path):
    coaches = COACH + "032,Missing,Coach,1,2,1,2,0,0,\n"
    response = generate(tmp_path / "plain", HEADER + PAIR + SINGLE, coaches=coaches)
    assert len(response.json()["matches"]) == 2
    assert response.json()["incomplete_instructors"] == [
        {"instructor_id": "032", "missing_fields": ["can_teach_adapted"]}]
    # Pool order never matters, so the only adapted need decides who stays out.
    response = generate(tmp_path / "adapted", coaches=coaches.replace("1,2,1,2,0,0,1", "1,2,1,2,0,0,0"), needs="1")
    group = _explained_group(response, "001", ["011", "012"], "qualification_failure")
    assert group["reason_details"]["unverified_instructors"] == [
        {"instructor_id": "032", "qualifications": ["adapted"]}]


@pytest.mark.parametrize(("first_age", "age", "coaches", "requirements"), [
    ("16", "18", COACH, ["adult"]),
    ("3", "2", "031,Sample,Coach,1,2,1,2,1,0,0\n"
     "032,Other,Coach,1,2,1,2,0,0,1\n", ["baby", "adapted"]),
], ids=["second-swimmer", "combined"])
def test_unassigned_qualification_checks_the_whole_pair(tmp_path, first_age, age, coaches, requirements):
    response = generate(
        tmp_path, first_age=first_age, age=age, coaches=coaches,
        needs="1" if len(requirements) > 1 else "0",
    )
    assert response.json()["matches"] == []
    group = _explained_group(response, "001", ["011", "012"], "qualification_failure")
    assert group["reason_details"]["requirements"] == [
        {"qualification": requirement, "swimmer_id": "012"} for requirement in requirements
    ]


@pytest.mark.parametrize(("choice", "history", "match_type", "label"), [
    ("keep", "", "pre-assigned", "kept"),
    ("reassign", dated("011", "031", 2) + dated("012", "031", 2), "continuity", "preserved for continuity"),
    ("reassign", "", "compatibility", "newly matched"),
], ids=["kept", "continuity", "new"])
def test_unassigned_competition_identifies_the_occupied_eligible_subset(tmp_path, choice, history, match_type, label):
    pair = PAIR.replace("001", "007")
    if choice == "keep":
        pair = pair.replace(",,", ",031,")
    response = generate(
        tmp_path, HEADER + pair + SINGLE, needs="1", third_needs="1", choice=choice,
        history=history, coaches="031,Sample,Coach,1,2,1,2,0,0,1\n"
        "032,Other,Coach,1,2,1,2,0,0,0\n",
    )
    group = _explained_group(response, "002", ["013"], "competing_assignment")
    assert group["reason_details"]["competing_assignments"] == [
        {"class_id": "007", "match_type": match_type},
    ]
    assert f"007 ({label})" in group["reason"]
    match, = response.json()["matches"]
    assert (match["class_id"], match["instructor_id"], match["match_type"]) == ("007", "031", match_type)


def test_unexpected_worker_error_is_private(tmp_path, monkeypatch):
    def crash(*args):
        raise RuntimeError("private-marker")

    monkeypatch.setattr(server, "run_solver", crash)
    response = generate(tmp_path)
    assert response.status_code == 500
    assert response.json()["error_kind"] == "solver_failed"
    assert "private-marker" not in response.text


@pytest.mark.parametrize("optimizer", ["flow", "cp_sat"])
def test_fixed_solver_without_feasible_result_reports_failure(tmp_path, monkeypatch, optimizer):
    from solvers.python_cpsat import solver_wrapper
    from solvers.python_cpsat.engine.config import CPSAT
    from solvers.python_cpsat.engine.fixed_class_workflow import cp_model
    from solvers.python_cpsat.engine.slot_flow import FlowSolver

    monkeypatch.setitem(CPSAT, "fixed_optimizer", optimizer)
    monkeypatch.setattr(cp_model.CpSolver, "Solve", lambda *_: cp_model.UNKNOWN)
    monkeypatch.setattr(FlowSolver, "solve", lambda *_: None)
    monkeypatch.setattr(solver_wrapper, "install_uncaught_exception_logging", lambda *_: None)
    monkeypatch.setattr(server, "run_solver", lambda _, request, result:
                        solver_wrapper.main([str(request), str(result)]))
    response = generate(tmp_path)
    assert response.status_code == 500
    assert response.json()["error_kind"] == "solver_failed"
    assert not list(tmp_path.glob("jobs/*/classes_filled.csv"))


def test_combined_result_rejects_swapped_bookings(tmp_path, monkeypatch):
    from solvers.python_cpsat import solver_wrapper

    original = solver_wrapper.compatibility_pass_fixed_rosters

    def swap_booking(*args, **kwargs):
        matches = original(*args, **kwargs)
        for match in matches:
            match["class_id"] = "002" if match["class_id"] == "001" else "001"
        return matches

    monkeypatch.setattr(solver_wrapper, "compatibility_pass_fixed_rosters", swap_booking)
    monkeypatch.setattr(solver_wrapper, "install_uncaught_exception_logging", lambda *_: None)
    monkeypatch.setattr(server, "run_solver", lambda _, request, result:
                        solver_wrapper.main([str(request), str(result)]))
    response = generate(tmp_path, HEADER + PAIR + SINGLE)
    assert response.status_code == 500
    assert response.json()["error_kind"] == "solver_failed"
    assert not list(tmp_path.glob("jobs/*/classes_filled.csv"))


@pytest.mark.parametrize("choice", ["keep", "reassign"])
def test_pair_over_two_years_apart_is_assigned_with_a_warning(tmp_path, choice):
    classes = HEADER + (PAIR.replace(",,", ",031,") if choice == "keep" else PAIR)
    response = generate(tmp_path, classes, age="10.5", choice=choice)
    assert response.status_code == 200, response.text
    match, = response.json()["matches"]
    assert match["instructor_id"] == "031"
    assert any("Booking 001 · Booked swimmers are more than two years apart" in w for w in response.json()["warnings"])


@pytest.mark.parametrize("fields", [{"level": "6"}])
def test_reversed_pair_is_kept_together(tmp_path, fields):
    classes = HEADER + PAIR.replace("011,012", "012,011") + SINGLE
    response = generate(tmp_path, classes, **fields)
    assert response.status_code == 200
    assert [m["class_id"] for m in response.json()["matches"]] == ["001"]
    path, = tmp_path.glob("jobs/*/classes_filled.csv")
    with path.open(encoding="utf-8", newline="") as stream:
        held = next(r for r in csv.DictReader(stream) if r["class_id"] == "001")
    assert held["instructor_id"] == "031"
    assert (held["swimmer_1_id"], held["swimmer_2_id"]) == ("012", "011")
    assert "difference" not in held["match_reason"]


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("private,a,b,winner", [
    (21, 20, 20, "002"), (10, 15, 5, "001"), (10, 10, 6, "002"),
    (10, 10, 10, "002"), (1, 30, None, "001"),
])
def test_private_pair_claims(tmp_path, private, a, b, winner, reverse):
    rows = [PAIR.strip() + ",semi-private", SINGLE.strip() + ",private"]
    if reverse:
        rows[0] = rows[0].replace("011,012", "012,011")
        rows.reverse()
    classes = HEADER.strip() + ",booking_type\n" + "\n".join(rows) + "\n"
    response = generate(tmp_path, classes, coaches=COACH + COACH.replace("031", "032"),
                        history=dated("013", "031", private) + dated("011", "031", a) + (dated("012", "031", b) if b else ""))
    assert response.status_code == 200, response.text
    matches = response.json()["matches"]
    assert len(matches) == 2
    preserved, = [m for m in matches if m["match_type"] == "continuity"]
    assert preserved["class_id"] == winner and preserved["instructor_id"] == "031"
    assert preserved["num_sessions"] == max(private, a, b or 0)
    if b is None:
        assert "partial_continuity" in preserved["flag_codes"]
        assert preserved["returning_swimmers"] == ["011"]
    displaced, = [m for m in matches if m["class_id"] != winner]
    assert "continuity_capacity_conflict" in displaced["flag_codes"]


@pytest.mark.parametrize("keep,protected", [(False, False), (True, False), (False, True)])
def test_adapted_coverage_before_a_backup_but_not_keep_or_a_protected_instructor(tmp_path, keep, protected):
    classes = HEADER + "001,Mon,09:00,09:30,032,011,\n" + SINGLE
    result = generate(tmp_path, classes, third_needs="1", choice="keep" if keep else "reassign",
                      coaches=COACH + "032,Other,Coach,1,2,1,2,0,0,1\n", 
                      history=dated("011", "032", 20) if protected else "011,032,A,20,1,reported,,\n")
    assert result.status_code == 200, result.text
    matches = {m["class_id"]: m for m in result.json()["matches"]}
    if keep:
        assert matches["001"]["match_type"] == "pre-assigned"
        assert matches["001"]["instructor_id"] == "032"
        waiting, = [r for r in result.json()["unassigned"] if r["swimmer_id"] == "013"]
        assert waiting["reason_code"] == "competing_assignment"
        assert "kept" in waiting["reason"]
    elif protected:
        assert (matches["001"]["match_type"], matches["001"]["instructor_id"]) == ("continuity", "032")
        waiting, = result.json()["unassigned_groups"]
        assert waiting["class_id"] == "002" and waiting["swap"]["replacement_id"] == "031"
    else:
        assert matches["001"]["instructor_id"] == "031"
        assert matches["002"]["instructor_id"] == "032"
        assert "continuity_displaced_for_coverage" in matches["001"]["flag_codes"]
        assert "fewer swimmers" in matches["001"]["reason"]
