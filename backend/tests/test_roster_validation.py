"""Operator generation must keep synthetic bookings intact or explain the correction."""

import csv
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import server
from backend.tests.test_jackrabbit_bundle import _test_services


SLOT = "class_id,day_of_week,start_time,end_time,instructor_id"
HEADER = SLOT + ",swimmer_1_id,swimmer_2_id\n"
PAIR = "001,Mon,09:00,09:30,,011,012\n"
SINGLE = "002,Mon,09:00,09:30,,013,\n"


def generate(tmp_path, classes=HEADER + PAIR, *, level="5", age="10", needs="0",
             notes="", choice="reassign", history=""):
    services = _test_services(tmp_path)
    files = {
        "classes": classes,
        "swimmers": (
            "swimmer_id,first_name,last_name,age,skill_level,has_special_needs,notes,swimmer_type_id\n"
            "011,First,Sample,8,4,0,,1\n"
            f"012,Second,Sample,{age},{level},{needs},{notes},1\n"
            "013,Third,Sample,8,4,0,,1\n"
        ),
        "instructors": (
            "instructor_id,first_name,last_name,primary_color_id,secondary_color_id,"
            "primary_style_id,secondary_style_id,can_teach_babies,can_teach_adults,can_teach_adapted\n"
            "031,Sample,Coach,1,2,1,2,0,0,0\n"
        ),
        "historical_pairings": "swimmer_id,instructor_id,session,num_sessions\n" + history,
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


@pytest.mark.parametrize(("fields", "reason"), [
    ({"level": "private-marker"}, "skill_level"),
    ({"level": "13"}, "skill_level"),
    ({"level": "6"}, "level"),
    ({"age": "10.1", "needs": ""}, "age"),
], ids=["malformed", "range", "level-gap", "partial-age-gap"])
def test_second_member(tmp_path, fields, reason):
    response = generate(tmp_path, **fields)
    assert response.status_code == 400
    body = response.json()
    assert body.get("error_kind") == "invalid_input"
    assert reason in body["error"] and "private-marker" not in body["error"]
    assert str(tmp_path) not in body["error"]


def test_keep_exclusion(tmp_path):
    response = generate(tmp_path, HEADER + PAIR.replace(",,", ",031,"),
                        choice="keep", notes="never Sample Coach")
    assert response.status_code == 400
    assert response.json().get("error_kind") == "invalid_input"
    assert "Reassign" in response.json()["error"]


def test_excluded_pair_stays_visible_after_continuity_and_optimization(tmp_path):
    response = generate(tmp_path, notes="avoid Sample Coach",
                        history="011,031,Past,2\n012,031,Past,2\n")
    assert response.status_code == 200
    assert response.json()["matches"] == []
    groups = response.json()["unassigned_groups"]
    assert len(groups) == 1
    assert groups[0]["ids"] == ["011", "012"] and groups[0]["class_id"] == "001"
    assert groups[0]["reason"]


def test_blank_level_retains_partial_pair_and_matches_other_booking(tmp_path):
    response = generate(tmp_path, HEADER + PAIR + SINGLE, level="")
    assert response.status_code == 200
    body = response.json()
    assert [(m["class_id"], m["swimmer_id"]) for m in body["matches"]] == [("002", "013")]
    assert body["unassigned_groups"][0]["missing_information"] == {"012": ["skill_level"]}
    path = next(Path(tmp_path).glob("jobs/*/classes_filled.csv"))
    with path.open(encoding="utf-8", newline="") as handle:
        rows = {r["class_id"]: r for r in csv.DictReader(handle)}
    assert [rows["001"][key] for key in ("swimmer_1_id", "swimmer_2_id", "instructor_id")] == ["011", "012", ""]


def test_unexpected_worker_error_is_private(tmp_path, monkeypatch):
    def crash(*args):
        raise RuntimeError("private-marker")

    monkeypatch.setattr(server, "run_solver", crash)
    response = generate(tmp_path)
    assert response.status_code == 500
    assert response.json()["error_kind"] == "solver_failed"
    assert "private-marker" not in response.text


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
