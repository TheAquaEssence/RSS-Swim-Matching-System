"""Synthetic counted history, isolated session selection and provenance."""

import csv
import io
import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import db, server
from backend.tests.test_jackrabbit_bundle import _test_services
from backend.tests.test_run_lifecycle import ready_run


HEADER = "swimmer_id,instructor_id,session,num_sessions\n"
PAIRS = HEADER + "00101,00302,Fall,7\n00102,00302,Fall,3\n"


def store(client, text=PAIRS):
    return client.post("/api/history/import", files={"file": ("history.csv", text, "text/csv")})


def test_upgrade_preserves_solver_origin(tmp_path):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as con:
        for step in db._MIGRATIONS[:3]:
            step(con)
        con.execute("PRAGMA user_version=3")
        con.execute("INSERT INTO sessions(id,label,imported_at) VALUES(1,'Old','unknown')")
        con.execute("INSERT INTO pairings(session_id,swimmer_id,instructor_id) VALUES(1,'01','02')")
    db.init_db(path)
    assert db.list_sessions_with_counts()[0]["sources"] == ["solver"]
    assert db.load_historical_pairings_csv() == HEADER + "01,02,Old,1\n"


def test_import_restart_retry_and_conflict_are_lossless(tmp_path):
    client = TestClient(server.create_app(_test_services(tmp_path)))
    assert store(client).status_code == 200
    restarted = TestClient(server.create_app(_test_services(tmp_path)))
    assert store(restarted).json()["imported"] == 0
    assert restarted.get("/api/historical_pairings").text == PAIRS
    conflict = store(restarted, HEADER + "00103,00301,Winter,1\n00101,00302,Fall,2\n")
    assert conflict.status_code == 409
    assert "count" in conflict.json()["error"]
    assert restarted.get("/api/historical_pairings").text == PAIRS
    sessions = restarted.get("/api/sessions").json()["sessions"]
    assert len(sessions) == 1 and sessions[0]["sources"] == ["history_csv"]


@pytest.mark.parametrize("row", ["1,2,X,0", "1,2,X", "1,2,,4", "1,2,X,4,extra", "1,2,X,3\n1,2,X,4"])
def test_invalid_history_never_imports(tmp_path, row):
    client = TestClient(server.create_app(_test_services(tmp_path)))
    assert store(client, HEADER + row + "\n").status_code == 400
    assert client.get("/api/sessions").json()["sessions"] == []


def test_run_history_modes_and_recovery(tmp_path, monkeypatch):
    services, client, _ = ready_run(tmp_path, monkeypatch)
    assert store(client, PAIRS + "00101,00301,Other,1\n").is_success
    sessions = client.get("/api/sessions").json()["sessions"]
    selected = next(row["id"] for row in sessions if row["label"] == "Fall")
    path = tmp_path / "history.csv"
    path.write_text(PAIRS)
    services.state.settings["last_selected_files"]["historical_pairings"] = str(path)

    def generate(source, ids):
        result = client.post("/api/generate", json={"assignment_choice": "reassign",
            "history_source": source, "selected_session_ids": ids})
        assert result.status_code == 200, result.text
        job = Path(services.state.last_job_dir)
        manifest = json.loads((job / "inputs" / "manifest.json").read_text())
        assert manifest["history"]["source"] == source
        assert manifest["history"]["session_ids"] == (ids if source == "database" else [])
        return (job / "historical_pairings_current.csv").read_text(), result.json()

    assert generate("csv", [999])[0] == PAIRS
    path.unlink()
    text, result = generate("database", [selected])
    assert text == PAIRS and result["matches"][0]["match_type"] == "continuity"
    assert generate("database", [])[0] == HEADER
    assert generate("none", [selected])[0] == HEADER
    assert len(list(csv.DictReader(io.StringIO(client.get("/api/historical_pairings").text)))) >= 3
    restarted = TestClient(server.create_app(_test_services(tmp_path)))
    assert restarted.get("/api/latest_generation_result").json()["history"]["source"] == "none"
    assert restarted.get("/api/sessions").json()["sessions"] == sessions


@pytest.mark.parametrize("source, ids", [("database", [999]), ("database", [True]),
    ("database", "1"), ("database", [0]), ("unknown", []), ("database", [1, 1])])
def test_bad_selection_rejected(tmp_path, monkeypatch, source, ids):
    services, client, _ = ready_run(tmp_path, monkeypatch)
    r = client.post("/api/generate", json={"assignment_choice": "reassign",
        "history_source": source, "selected_session_ids": ids})
    assert r.status_code in (400, 422)
    assert not services.state.last_job_dir
