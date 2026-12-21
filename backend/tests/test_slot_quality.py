"""Exercise the real worker, persisted review and both exports on synthetic inputs."""

import csv
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import server
from backend.tests.roster_support import _test_services
from data_generation.reconcile_fixed_roster import _pdf_cells


def generate(root, bookings, types, *, reverse=False, traits="2,1,2,1", history=None):
    root.mkdir()
    services = _test_services(root)
    services.state.settings.update(history_source="none", history_notice_shown=True)
    services.state.settings["last_selected_files"]["historical_pairings"] = ""
    tables = {
        "classes": (
            "class_id,day_of_week,start_time,end_time,instructor_id,swimmer_1_id,swimmer_2_id,session",
            [f"{cid},Mon,09:00,09:30,,{ids},{term}" for cid, ids, term in bookings],
        ),
        "swimmers": (
            "swimmer_id,first_name,last_name,age,skill_level,has_special_needs,notes,swimmer_type_id",
            [f"0{i},Test,Sample,8,4,0,,{kind}" for i, kind in enumerate(types, 1)],
        ),
        "instructors": (
            "instructor_id,first_name,last_name,primary_color_id,secondary_color_id,"
            "primary_style_id,secondary_style_id,can_teach_babies,can_teach_adults,can_teach_adapted",
            ["031,Sample,Coach,1,2,1,2,0,0,0", f"032,Other,Coach,{traits},0,0,0"],
        ),
    }
    if history:
        services.state.settings["history_source"] = "csv"
        tables["historical_pairings"] = (
            "swimmer_id,instructor_id,session,num_sessions,history_version,evidence,slot_start,role,class_id",
            ["01,032,Prior,,1,enrollment,,,001" if history == "enrollment"
             else "01,032,Prior,,1,actual,2026-03-01T10:00,cover,001"],
        )
    for key, (header, rows) in tables.items():
        path = root / f"{key}.csv"
        path.write_text(
            "\n".join([header, *(rows[::-1] if reverse else rows)]) + "\n",
            encoding="utf-8",
        )
        services.state.settings["last_selected_files"][key] = str(path)
    client = TestClient(server.create_app(services))
    result = client.post("/api/generate", json={}).json()
    assert result["ok"], result.get("error")
    job = Path(services.state.last_job_dir)
    with (job / "classes_filled.csv").open(encoding="utf-8-sig") as stream:
        rows = list(csv.DictReader(stream))
    return client, job, result, rows


def test_term_and_bookings_survive_worker_restart(tmp_path):
    bookings = [(f"00{i}", f"0{i},", "Spring") for i in range(1, 4)]
    original = None
    for reverse in (False, True):
        _, _, result, rows = generate(
            tmp_path / str(reverse),
            bookings,
            "888" if reverse else "123",
            reverse=reverse,
        )
        tie = result["summary"]["shortage"]
        assert tie["term"] == "Spring" and len(tie["selected"]) == 2
        assert len(rows) == 3 and all("Spring" in r["match_reason"] for r in rows)
        assert [r["class_id"] for r in rows if not r["instructor_id"]] == tie["open"]
        assert (
            result["unassigned_groups"][0]["reason_details"][
                "eligible_instructor_count"
            ]
            == 2
        )
        if reverse:
            assert tie == original
        else:
            original = tie
    bookings[0] = ("001", "01,", "Fall")
    _, _, result, _ = generate(tmp_path / "mixed", bookings, "123")
    assert result["summary"]["shortage"]["term"] is None


@pytest.mark.parametrize("types", ["88", "18", "81", "12"])
def test_scores_agree_across_review_and_reports(tmp_path, types):
    client, job, result, rows = generate(
        tmp_path / types, [("001", "01,02", "Fall")], types
    )
    (match,) = result["matches"]
    summary = result["summary"]
    assert summary["assigned_swimmers"] == 2
    assert (
        summary["assessed_swimmers"] == match["assessed_count"] == 2 - types.count("8")
    )
    assert summary["unassessed_swimmers"] == types.count("8")
    breakdown = client.get("/xai/api/match/0").json()["breakdown"]
    comparison = client.get("/xai/api/match/0/alternatives").json()
    score = match["compatibility_score"]
    assert (
        summary["average_compatibility"]
        == score
        == breakdown["score"]
        == comparison["current"]["score"]
    )
    assert [match[f"swimmer_{i}_score"] for i in (1, 2)] == [
        m["score"] for m in breakdown["member_scores"]
    ]
    assert all(
        a["assessed_count"] == match["assessed_count"]
        for a in comparison["alternatives"]
    )
    if types == "88":
        assert summary["avg_confidence"] is None and match["confidence"] is None
        assert rows[0]["match_confidence"] == ""
        assert score is None and all(
            a["score"] is None for a in comparison["alternatives"]
        )
        assert not {
            "weak_individual_compatibility",
            "compatibility_below_50",
        }.intersection(match["flag_codes"])
    label = "Insufficient information" if score is None else f"{score:.1f}%"
    assert rows[0]["compatibility_score"] == label
    assert label in (job / "report.txt").read_text()
    cells = _pdf_cells(job / "matching_report.pdf")
    assert cells[cells.index("Average compatibility") + 1] == label


@pytest.mark.parametrize(
    "types,traits,code,maximum,minimum",
    [
        ("17", "1,2,1,3", "fairness", 84.89, 77.47),
        ("35", "1,2,4,1", "familiarity", 20.88, 15.38),
    ],
)
def test_quality_decision_reaches_review_and_reports(
    tmp_path, types, traits, code, maximum, minimum
):
    client, job, result, rows = generate(
        tmp_path / code,
        [("001", "01,", "Fall"), ("002", "02,", "Fall")],
        types,
        traits=traits,
        history="cover" if code == "familiarity" else None,
    )
    quality = result["summary"]["quality"]
    assert quality["maximum_average"] == maximum
    assert quality["minimum"] == minimum
    assert quality["average"] == result["summary"]["average_compatibility"]
    index = next(i for i, m in enumerate(result["matches"]) if m["class_id"] == "001")
    match = result["matches"][index]
    assert match["instructor_id"] == "032" and match["match_type"] == "compatibility"
    (reason,) = match["decision_reasons"]
    assert reason["code"] == code
    assert reason["alternative_instructor_id"] == "031"
    if code == "familiarity":
        assert "insufficient_teaching_history" not in match["flag_codes"]
        assert reason["gap"] == 3.85 and reason["threshold"] == 5
    assert client.get(f"/xai/api/match/{index}").json()["match"] == match
    assert (
        next(r for r in rows if r["class_id"] == "001")["match_reason"]
        == match["reason"]
    )
    assert match["reason"] in (job / "report.txt").read_text()
    assert ("Fairness" if code == "fairness" else "Familiar") in " ".join(
        _pdf_cells(job / "matching_report.pdf")
    )


def test_enrollment_does_not_earn_familiarity(tmp_path):
    _, _, result, _ = generate(
        tmp_path / "enrollment", [("001", "01,", "Fall"), ("002", "02,", "Fall")],
        "35", traits="1,2,4,1", history="enrollment",
    )
    match = next(m for m in result["matches"] if m["class_id"] == "001")
    assert "insufficient_teaching_history" in match["flag_codes"]
    assert match["instructor_id"] == "031"
    assert not match["familiar_instructors"]["01"]
    assert not match.get("decision_reasons")
