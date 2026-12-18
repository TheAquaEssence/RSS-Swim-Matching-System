"""Functional XAI router tests with the real DataManager and WhatIfEngine.

Ported from the retired Flask suite (frontend/xai_dashboard/tests/test_app.py)
so route behavior — not just status codes — stays covered under FastAPI.
"""
import csv
import json
import shutil
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core.scoring import CompatibilityScorer, RankingLoader, SCORING_WEIGHTS

WORKSPACE_ROOT = Path(__file__).resolve().parents[2]
SOURCE_DIR = WORKSPACE_ROOT / "data" / "source"


@pytest.fixture
def sample_job_dir(tmp_path):
    result = {
        "ok": True,
        "summary": {
            "classes": 2,
            "assigned_swimmers": 3,
            "unassigned_swimmers": 0,
            "avg_confidence": 70.0,
        },
        "matches": [
            {
                "type": "individual",
                "swimmer_id": 1,
                "swimmer_name": "Alice",
                "instructor_id": 10,
                "instructor_name": "Coach A",
                "confidence": 85.0,
                "compatibility_score": 78.5,
                "reason": "Compatibility match",
                "continuity_dispute": False,
                "flag_codes": ["non_response_swimmer_type"],
                "review_severity": "review",
            },
        ],
        "unassigned": [],
        "result_files": {"profiles": "profiles.json"},
    }
    profiles = {
        "swimmers": {
            "1": {
                "swimmer_id": 1,
                "name": "Alice",
                "swimmer_type_id": 2,
                "swimmer_type_name": "Fearless",
                "skill_level": 3,
                "age": 7,
                "has_special_needs": False,
                "notes": "",
                "pair_id": None,
            }
        },
        "instructors": {
            "10": {
                "instructor_id": 10,
                "name": "Coach A",
                "primary_color_id": 1,
                "primary_color_name": "Blue",
                "secondary_color_id": 2,
                "secondary_color_name": "Orange",
                "primary_style_id": 1,
                "primary_style_name": "Motivational",
                "secondary_style_id": 3,
                "secondary_style_name": "Technique",
                "is_team_captain": False,
                "can_teach_adapted": True,
                "can_teach_adults": False,
                "can_teach_babies": False,
                "can_teach_NL": True,
            }
        },
    }
    (tmp_path / "result.json").write_text(json.dumps(result), encoding="utf-8")
    (tmp_path / "profiles.json").write_text(json.dumps(profiles), encoding="utf-8")
    return tmp_path


@pytest.fixture
def client(sample_job_dir):
    from backend.xai_router import create_xai_router

    app = FastAPI()
    app.include_router(
        create_xai_router(
            get_job_dir=lambda: str(sample_job_dir),
            source_dir=str(SOURCE_DIR),
        )
    )
    return TestClient(app)


def test_index_returns_html(client):
    resp = client.get("/xai/")
    assert resp.status_code == 200
    assert "html" in resp.text.lower()
    assert 'class="product-nav-link" href="/"' in resp.text
    assert '<span>Matching</span>' in resp.text
    assert 'class="product-nav-link active" href="/xai/" aria-current="page"' in resp.text
    assert '<span>Explainability</span>' in resp.text
    assert 'src="/shared/ui_utils.js"' in resp.text
    assert 'src="/xai/static/dashboard.js' in resp.text
    assert 'href="/xai/static/dashboard.css' in resp.text
    assert 'href="/styles/workspace.css' in resp.text


def test_api_matches_returns_real_data(client):
    data = client.get("/xai/api/matches").json()
    assert data["ok"]
    assert len(data["matches"]) == 1
    assert data["summary"]["classes"] == 2


def test_api_match_detail_includes_profiles(client):
    data = client.get("/xai/api/match/0").json()
    assert data["ok"]
    assert data["match"]["swimmer_name"] == "Alice"


def test_legacy_scoring_is_flagged_when_request_caps_both_totals(client, sample_job_dir):
    profile_path = sample_job_dir / "profiles.json"
    profiles = json.loads(profile_path.read_text(encoding="utf-8"))
    profiles["swimmers"]["1"].update(swimmer_type_id=1, notes="prefer Coach A")
    profiles["instructors"]["10"].update(
        primary_color_id=1, secondary_color_id=1, primary_style_id=1, secondary_style_id=5,
    )
    profile_path.write_text(json.dumps(profiles), encoding="utf-8")
    result_path = sample_job_dir / "result.json"
    result = json.loads(result_path.read_text(encoding="utf-8"))
    # Before component bounds, the colour score was 114.29 and the base was 103.30.
    result["matches"][0]["compatibility_score"] = 100
    result_path.write_text(json.dumps(result), encoding="utf-8")

    detail = client.get("/xai/api/match/0").json()
    assert detail["legacy_scoring"] is True
    assert detail["match"]["compatibility_score"] == detail["breakdown"]["score"] == 100
    assert detail["breakdown"]["color_score"] == 100
    assert detail["breakdown"]["base_score"] == 96.16


@pytest.mark.parametrize(("expected_result", "color_id", "other_color_id", "stored_color_id"), [
    pytest.param("success", "001", "4", 1, id="legacy-padded"),
    pytest.param("success", "1.0", "4", 1, id="legacy-decimal"),
    pytest.param("ambiguous", "001", "1", 1, id="legacy-ambiguous-padding"),
    pytest.param("ambiguous", "0_1", "1", 1, id="legacy-ambiguous-underscore"),
    pytest.param("ambiguous", "9007199254740993", "9007199254740992", 9007199254740992, id="legacy-ambiguous-precision"),
    pytest.param("success", "001", "1", "001", id="exact-padded"),
    pytest.param("success", "0_1", "1", "0_1", id="exact-underscore"),
    pytest.param("success", "9007199254740993", "9007199254740992", "9007199254740993", id="exact-large-id"),
    pytest.param("missing", "001", "4", "1", id="missing-exact-id"),
])
def test_frozen_references_use_numeric_equivalence_only_for_legacy_profiles(
    client, sample_job_dir, expected_result, color_id, other_color_id, stored_color_id,
):
    expected = client.get("/xai/api/match/0").json()["breakdown"]
    frozen = sample_job_dir / "reference_inputs"
    shutil.copytree(SOURCE_DIR, frozen)
    for basename, id_col, plain, padded in (
        ("personality_colors", "color_id", "1", color_id),
        ("swimmer_type_color_rankings", "color_id", "1", color_id),
        ("instructor_styles", "style_id", "1", "001"),
        ("swimmer_type_style_rankings", "style_id", "1", "001"),
        ("swimmer_types", "swimmer_type_id", "2", "002"),
        ("swimmer_type_color_rankings", "swimmer_type_id", "2", "002"),
        ("swimmer_type_style_rankings", "swimmer_type_id", "2", "002"),
    ):
        path = frozen / f"{basename}.csv"
        with path.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            headers = reader.fieldnames
            rows = list(reader)
        for row in rows:
            if row[id_col] == plain:
                row[id_col] = padded
            elif id_col == "color_id" and row[id_col] == "4":
                row[id_col] = other_color_id
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, headers)
            writer.writeheader()
            writer.writerows(rows)

    profiles_path = sample_job_dir / "profiles.json"
    profiles = json.loads(profiles_path.read_text(encoding="utf-8"))
    instructor = profiles["instructors"]["10"]
    # Legacy profiles.json stored IDs as JSON numbers after int(float(csv_id)).
    instructor["primary_color_id"] = stored_color_id
    if isinstance(stored_color_id, str):
        profiles["swimmers"]["1"]["swimmer_type_id"] = "002"
        instructor.update(secondary_color_id="2", primary_style_id="001", secondary_style_id="3")
    profiles_path.write_text(json.dumps(profiles), encoding="utf-8")
    before = profiles_path.read_bytes()

    detail = client.get("/xai/api/match/0")
    if expected_result == "success":
        assert detail.is_success, detail.text
        assert detail.json()["breakdown"] == expected
    else:
        assert detail.status_code == 400, detail.text
        message = detail.json()["detail"]
        if expected_result == "ambiguous":
            assert f"ambiguous colour ID {stored_color_id}" in message
            assert repr(color_id) in message and repr(other_color_id) in message
        else:
            assert f"colour ID {stored_color_id!r}" in message
        assert "generate a new run" in message
    assert profiles_path.read_bytes() == before


def test_api_match_not_found(client):
    assert client.get("/xai/api/match/99").status_code == 404


def test_api_swap_returns_current_assignment(client):
    data = client.post(
        "/xai/api/what-if/swap",
        json={"swimmer_id": 1, "current_instructor_id": 10},
    ).json()
    assert data["ok"]
    assert "current" in data


def test_api_tune_returns_rescored_results(client):
    data = client.post(
        "/xai/api/what-if/tune",
        json={"weights": {"color_vs_style": 0.7}},
    ).json()
    assert data["ok"]
    assert data["hypothetical"] is True
    assert isinstance(data["results"], list)


def test_overview_distinguishes_missing_result_from_completed_empty_job(client, sample_job_dir):
    result = sample_job_dir / "result.json"
    result.unlink()
    assert client.get("/xai/").status_code == 200
    assert client.get("/xai/api/overview").json()["has_result"] is False
    result.write_text('{"ok": true, "matches": []}', encoding="utf-8")
    assert client.get("/xai/api/overview").json()["has_result"] is True


def test_api_overview_shape(client):
    data = client.get("/xai/api/overview").json()
    assert data["ok"]
    assert "summary" in data
    assert "confidence_distribution" in data
    assert "type_breakdown" in data
    assert isinstance(data["confidence_distribution"]["counts"], list)
    assert len(data["confidence_distribution"]["buckets"]) == 10
    assert len(data["flagged"]) == 1
    assert data["flagged"][0]["review_severity"] == "review"


def test_api_match_alternatives(client):
    data = client.get("/xai/api/match/0/alternatives").json()
    assert data["ok"]
    assert "current" in data
    assert isinstance(data["alternatives"], list)


def test_api_match_alternatives_not_found(client):
    assert client.get("/xai/api/match/99/alternatives").status_code == 404


def test_shared_ui_utils_is_served():
    import backend.server as server

    with TestClient(server.app) as full_client:
        resp = full_client.get("/shared/ui_utils.js")
    assert resp.status_code == 200
    assert "window.AquaUi" in resp.text


@pytest.fixture
def fixed_pair_job(sample_job_dir):
    result_path = sample_job_dir / "result.json"
    profile_path = sample_job_dir / "profiles.json"
    profiles = json.loads(profile_path.read_text(encoding="utf-8"))
    swimmer = profiles["swimmers"]["1"]
    profiles["swimmers"]["001"] = dict(swimmer, swimmer_id="001", age=17, notes="prefer Coach A")
    profiles["swimmers"]["002"] = dict(
        swimmer, swimmer_id="002", age=18, swimmer_type_id=1, has_special_needs=True,
        notes="never Coach B",
    )
    current = profiles["instructors"]["10"]
    current["can_teach_adults"] = True
    profiles["instructors"]["11"] = dict(
        current, instructor_id=11, name="Coach B", can_teach_adapted=False, can_teach_adults=False,
    )
    result = {
        "ok": True,
        "matches": [
            {"type": "pair", "swimmer_1_id": "001", "swimmer_2_id": "002", "instructor_id": 10},
            {"type": "individual", "swimmer_id": 1, "instructor_id": 11},
        ],
    }
    result_path.write_text(json.dumps(result), encoding="utf-8")
    profile_path.write_text(json.dumps(profiles), encoding="utf-8")
    return result_path, profile_path


def test_pair_comparisons_use_production_aggregation_and_bonus(client, fixed_pair_job):
    before = [path.read_bytes() for path in fixed_pair_job]
    rankings = RankingLoader(SOURCE_DIR).load_all()
    scorer = CompatibilityScorer(*rankings)
    weights = {"color_vs_style": 0.7}
    tuned = CompatibilityScorer(*rankings, weights={**SCORING_WEIGHTS, **weights})
    args = ("2", "1", "1", "2", "1", "3", "NR")
    base, first, second = scorer.score_pair(*args)
    assert first != second
    expected = base + 15
    expected_tuned = tuned.score_pair(*args)[0] + 15
    detail = client.get("/xai/api/match/0").json()
    assert "swimmers" not in detail
    assert detail["swimmer"]["swimmer_id"] == "001"
    breakdown = detail["breakdown"]
    assert [member["score"] for member in breakdown["member_scores"]] == [first, second]
    assert breakdown["base_score"] == base
    assert breakdown["request_bonus"] == 15
    assert breakdown["score"] == expected
    assert client.get("/xai/api/match/0/alternatives").json()["current"]["score"] == expected
    comparison = client.post("/xai/api/what-if/tune", json={"weights": weights}).json()["results"][0]
    assert comparison["swimmer_ids"] == ["001", "002"]
    assert comparison["original_score"] == expected
    assert comparison["tuned_score"] == expected_tuned
    assert comparison["delta"] == round(expected_tuned - expected, 2)
    assert [path.read_bytes() for path in fixed_pair_job] == before


@pytest.mark.parametrize("missing_name", [False, True])
def test_relax_preserves_other_blockers_and_fixed_booking(client, fixed_pair_job, missing_name):
    result_path, profile_path = fixed_pair_job
    if missing_name:
        result = json.loads(result_path.read_text(encoding="utf-8"))
        result["matches"].pop(0)
        result["unassigned_groups"] = [{"class_id": "007", "ids": ["001", "002"]}]
        result_path.write_text(json.dumps(result), encoding="utf-8")
        profiles = json.loads(profile_path.read_text(encoding="utf-8"))
        profiles["swimmers"]["002"]["missing_information"] = {"002": ["last_name"]}
        profile_path.write_text(json.dumps(profiles), encoding="utf-8")
    before = [path.read_bytes() for path in fixed_pair_job]
    data = client.post(
        "/xai/api/what-if/relax", json={"swimmer_id": "001", "constraint": "adapted"},
    ).json()
    assert data["ok"] and data["hypothetical"]
    assert "eligible_instructors" not in data
    affected, = data["affected_instructors"]
    assert affected["instructor_id"] == 11
    assert affected["eligible"] is False
    assert affected["aggregation"] == "harmonic_mean"
    remaining = {"excluded by swimmer notes", "adults", "instructor already assigned to another group"}
    if missing_name:
        remaining.add("missing swimmer information")
    assert set(affected["blocked_by"]) == remaining | {"adapted"}
    assert set(affected["remaining_blockers"]) == remaining
    assert [path.read_bytes() for path in fixed_pair_job] == before


@pytest.mark.parametrize("route, body", [
    ("relax", {"swimmer_id": 1, "constraint": "instructor already assigned to another group"}),
    ("tune", {"weights": {"color_vs_style": 1.5}}),
    ("tune", {"weights": {"color_vs_style": False}}),
    ("tune", {"weights": {"style_primary": 50}}),
    ("tune", {"weights": {"unknown": 0.5}}),
])
def test_reject_invalid_scenarios(client, route, body):
    assert client.post(f"/xai/api/what-if/{route}", json=body).status_code == 400
