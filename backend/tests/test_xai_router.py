"""Tests for the XAI dashboard routes mounted in FastAPI."""
from pathlib import Path
from types import SimpleNamespace

import pytest
from unittest.mock import MagicMock, patch
from fastapi import FastAPI
from fastapi.testclient import TestClient


@pytest.fixture
def client():
    """TestClient with DataManager and WhatIfEngine mocked for the duration of each test."""
    with patch("backend.xai_router.DataManager") as mock_dm_cls, \
         patch("backend.xai_router.WhatIfEngine") as mock_engine_cls:

        mock_dm = MagicMock()
        mock_dm.has_result = True
        mock_dm.summary = {"assigned": 10, "unassigned": 2, "avg_confidence": 75.0, "total_classes": 5}
        mock_dm.matches = [{"idx": 0, "swimmer_id": 1, "instructor_id": 1, "confidence": 80}]
        mock_dm.unassigned = []
        _match = {"idx": 0, "swimmer_id": 1, "instructor_id": 1, "confidence": 80}
        mock_dm.get_match.side_effect = lambda idx: _match if idx == 0 else None
        mock_dm.get_swimmer.return_value = {"swimmer_id": 1, "first_name": "Alice", "last_name": "Smith"}
        mock_dm.get_instructor.return_value = {"instructor_id": 1, "name": "Bob Jones"}
        mock_dm.all_instructors.return_value = []
        mock_dm.get_confidence_distribution.return_value = {"buckets": [], "counts": []}
        mock_dm.get_type_breakdown.return_value = {"continuity": 0, "compatibility": 1}
        mock_dm.get_flagged_matches_with_reasons.return_value = []
        mock_dm_cls.return_value = mock_dm

        mock_engine = MagicMock()
        mock_engine.score_swimmer_instructor.return_value = {"score": 80, "breakdown": {}}
        mock_engine.score_group.return_value = {"score": 80, "breakdown": {}}
        mock_engine.ranked_replacements.return_value = []
        mock_engine.replacement_blocks.return_value = []
        mock_engine.check_constraints.return_value = []
        mock_engine_cls.return_value = mock_engine

        from backend.xai_router import create_xai_router

        app = FastAPI()
        router = create_xai_router(
            get_job_dir=lambda: "/tmp/fake_job",
            source_dir="/tmp/fake_src",
        )
        app.include_router(router)
        # yield inside the with-block so patches stay active during each test
        yield TestClient(app)


# ---------------------------------------------------------------------------
# GET routes
# ---------------------------------------------------------------------------

def test_matches_returns_200(client):
    resp = client.get("/xai/api/matches")
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert "matches" in data


def test_overview_returns_200(client):
    resp = client.get("/xai/api/overview")
    assert resp.status_code == 200
    assert resp.json()["ok"] is True


def test_match_detail_returns_200(client):
    resp = client.get("/xai/api/match/0")
    assert resp.status_code == 200
    assert resp.json()["ok"] is True


def test_match_detail_404_on_missing(client):
    resp = client.get("/xai/api/match/9999")
    assert resp.status_code == 404


def test_alternatives_returns_200(client):
    resp = client.get("/xai/api/match/0/alternatives")
    assert resp.status_code == 200
    assert resp.json()["ok"] is True
    assert resp.json()["alternatives"] == []


def test_pair_alternatives_and_swap_keep_route_shapes_and_stable_ties(monkeypatch):
    from backend import xai_router

    profiles = {
        sid: {"swimmer_id": sid, "swimmer_type_id": 1, "age": 7, "skill_level": 3, "has_special_needs": needs}
        for sid, needs in (("001", False), ("002", True))
    }
    instructor_ids = ["01", "1", "007", "006", "005", "004", "003"]
    instructors = {
        iid: {
            "instructor_id": iid, "name": f"Sample Coach {iid}",
            "primary_color_id": 1, "secondary_color_id": 2,
            "primary_style_id": 1, "secondary_style_id": 2,
            "can_teach_babies": False, "can_teach_adults": False, "can_teach_adapted": iid != "1",
        }
        for iid in instructor_ids
    }
    matches = [
        {"type": "pair", "swimmer_1_id": "001", "swimmer_2_id": "002", "instructor_id": "01"},
        {"type": "individual", "swimmer_id": "003", "instructor_id": "1"},
    ]
    manager = SimpleNamespace(
        matches=matches,
        get_match=lambda idx: matches[idx] if 0 <= idx < len(matches) else None,
        get_swimmer=profiles.get,
        get_instructor=instructors.get,
        all_instructors=lambda: list(instructors.values()),
    )
    monkeypatch.setattr(xai_router, "DataManager", lambda _: manager)
    app = FastAPI()
    source = Path(__file__).resolve().parents[2] / "data/source"
    app.include_router(xai_router.create_xai_router(get_job_dir=lambda: "", source_dir=str(source)))
    with TestClient(app) as client:
        indexed = client.get("/xai/api/match/0/alternatives").json()
        missing_match = client.get("/xai/api/match/9/alternatives")
        swapped = client.post(
            "/xai/api/what-if/swap", json={"swimmer_id": "002", "current_instructor_id": "01"},
        ).json()

    assert missing_match.status_code == 404
    assert indexed["ok"] is swapped["ok"] is True
    assert indexed["current"] == swapped["current"]
    assert [row["instructor_id"] for row in indexed["alternatives"]] == instructor_ids[1:6]
    assert [row["instructor_id"] for row in swapped["alternatives"]] == instructor_ids[1:]
    assert all(row["delta"] == 0 for row in swapped["alternatives"])
    assert indexed["alternatives"] == [
        {key: val for key, val in row.items() if key != "delta"} for row in swapped["alternatives"][:5]
    ]
    blocked = indexed["alternatives"][0]
    assert blocked["blocked_by"] == ["adapted", "instructor already assigned to another group"]
    assert blocked["eligible"] is False
    assert indexed["alternatives"][1]["eligible"] is True


# ---------------------------------------------------------------------------
# POST routes — CSRF protection (Content-Type enforcement)
# ---------------------------------------------------------------------------

def test_swap_rejects_form_encoded(client):
    resp = client.post(
        "/xai/api/what-if/swap",
        content="swimmer_id=1&current_instructor_id=2",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert resp.status_code == 415


def test_relax_rejects_form_encoded(client):
    resp = client.post(
        "/xai/api/what-if/relax",
        content="swimmer_id=1&constraint=adapted",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert resp.status_code == 415


def test_tune_rejects_form_encoded(client):
    resp = client.post(
        "/xai/api/what-if/tune",
        content="weights={}",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert resp.status_code == 415


def test_reload_rejects_form_encoded(client):
    resp = client.post(
        "/xai/api/reload",
        content="",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert resp.status_code == 415


def test_swap_accepts_json(client):
    resp = client.post(
        "/xai/api/what-if/swap",
        json={"swimmer_id": "1", "current_instructor_id": "2"},
    )
    assert resp.status_code != 415


def test_reload_accepts_json(client):
    resp = client.post("/xai/api/reload", json={})
    assert resp.status_code != 415


def test_alternatives_rank_unequal_scores_with_signed_deltas_and_reasons(monkeypatch):
    from backend import xai_router

    profiles = {
        sid: {"swimmer_id": sid, "swimmer_type_id": 1, "age": 7, "skill_level": 3, "has_special_needs": needs}
        for sid, needs in (("001", False), ("002", True))
    }
    traits = {
        "01": (2, 3, 3, 4),
        "02": (1, 2, 1, 2),
        "03": (4, 3, 6, 5),
        "04": (3, 4, 2, 1),
        "05": (1, 4, 5, 6),
        "06": (4, 1, 4, 3),
    }
    instructors = {
        iid: {
            "instructor_id": iid, "name": f"Sample Coach {iid}",
            "primary_color_id": pc, "secondary_color_id": sc,
            "primary_style_id": ps, "secondary_style_id": ss,
            "can_teach_babies": False, "can_teach_adults": False, "can_teach_adapted": iid != "04",
        }
        for iid, (pc, sc, ps, ss) in traits.items()
    }
    matches = [{"type": "pair", "swimmer_1_id": "001", "swimmer_2_id": "002", "instructor_id": "01"}]
    manager = SimpleNamespace(
        matches=matches,
        get_match=lambda idx: matches[idx] if 0 <= idx < len(matches) else None,
        get_swimmer=profiles.get,
        get_instructor=instructors.get,
        all_instructors=lambda: list(instructors.values()),
    )
    monkeypatch.setattr(xai_router, "DataManager", lambda _: manager)
    app = FastAPI()
    source = Path(__file__).resolve().parents[2] / "data/source"
    app.include_router(xai_router.create_xai_router(get_job_dir=lambda: "", source_dir=str(source)))
    with TestClient(app) as client:
        indexed = client.get("/xai/api/match/0/alternatives").json()
        swapped = client.post(
            "/xai/api/what-if/swap", json={"swimmer_id": "002", "current_instructor_id": "01"},
        ).json()

    for rows in (indexed["alternatives"], swapped["alternatives"]):
        scores = [row["score"] for row in rows]
        assert scores == sorted(scores, reverse=True)
        assert len(set(scores)) > 1
    current = swapped["current"]["score"]
    deltas = [row["delta"] for row in swapped["alternatives"]]
    assert deltas == [round(row["score"] - current, 2) for row in swapped["alternatives"]]
    assert any(delta > 0 for delta in deltas) and any(delta < 0 for delta in deltas)
    reasons = {row["instructor_id"]: row["why_not"] for row in swapped["alternatives"]}
    assert reasons["04"] == "Not eligible: adapted"
    assert all(
        reason == "Available qualified replacement (compatibility comparison)"
        for iid, reason in reasons.items() if iid != "04"
    )
