"""Synthetic counted history, isolated session selection and provenance."""

import csv
import io
import json
import sqlite3
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from backend import db, server
from backend.tests.roster_support import _test_services, ready_run


HEADER = "swimmer_id,instructor_id,session,num_sessions\n"
PAIRS = HEADER + "00101,00302,Fall,7\n00102,00302,Fall,3\n"


def backups(job):
    """Reported lessons with each past instructor who is not protected, by swimmer."""
    details = json.loads((job / "history_evidence.json").read_text())
    return {sid: {iid: past["counts"]["reported"] for iid, past in facts["backups"].items()} for sid, facts in details.items()}


def store(client, text=PAIRS):
    return client.post(
        "/api/history/import", files={"file": ("history.csv", text, "text/csv")}
    )


def test_upgrade_preserves_solver_origin(tmp_path):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as con:
        for step in db._MIGRATIONS[:3]:
            step(con)
        con.execute("PRAGMA user_version=3")
        con.execute(
            "INSERT INTO sessions(id,label,imported_at) VALUES(1,'Old','unknown')"
        )
        con.execute(
            "INSERT INTO pairings(session_id,swimmer_id,instructor_id) VALUES(1,'01','02')"
        )
    db.init_db(path)
    assert db.list_sessions_with_counts()[0]["sources"] == ["solver"]
    assert "proposal" in db.load_historical_pairings_csv()
    assert db.history_snapshot([1])[0] == HEADER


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


@pytest.mark.parametrize(
    "row",
    ["A,2,X,3", "1,2,X,0", "1,2,X", "1,2,,4", "1,2,X,4,extra", "1,2,X,3\n1,2,X,4"],
)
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
        result = client.post(
            "/api/generate",
            json={
                "assignment_choice": "reassign",
                "history_source": source,
                "selected_session_ids": ids,
            },
        )
        assert result.status_code == 200, result.text
        job = Path(services.state.last_job_dir)
        manifest = json.loads((job / "inputs" / "manifest.json").read_text())
        assert manifest["history"]["source"] == source
        assert manifest["history"]["session_ids"] == (
            ids if source == "database" else []
        )
        # Counts without dates protect nobody, so every past instructor is a backup.
        assert (job / "historical_pairings_current.csv").read_text() == HEADER
        return backups(job), result.json()

    used = {"00101": {"00302": 7}, "00102": {"00302": 3}}

    text, result = generate("csv", [999])
    assert text == used and result["matches"][0]["match_type"] == "continuity"
    # A missing prior selection would fail generation if it were read again.
    path.unlink()
    text, result = generate("database", [selected])
    assert text == used and result["matches"][0]["match_type"] == "continuity"
    assert generate("database", [])[0] == {}
    # A readable old CSV must not leak into a no-history run either.
    path.write_text(PAIRS)
    with monkeypatch.context() as patch:
        snapshot = Mock(wraps=services.repository.history_snapshot)
        load_csv = Mock(wraps=services.repository.load_historical_pairings_csv)
        patch.setattr(services.repository, "history_snapshot", snapshot)
        patch.setattr(services.repository, "load_historical_pairings_csv", load_csv)
        assert generate("none", [selected])[0] == {}
        snapshot.assert_not_called()
        load_csv.assert_not_called()
    assert (
        len(
            list(
                csv.DictReader(io.StringIO(client.get("/api/historical_pairings").text))
            )
        )
        >= 3
    )
    restarted = TestClient(server.create_app(_test_services(tmp_path)))
    assert (
        restarted.get("/api/latest_generation_result").json()["history"]["source"]
        == "none"
    )
    assert restarted.get("/api/sessions").json()["sessions"] == sessions


@pytest.mark.parametrize("with_current_relationships", [True, False])
def test_generation_filters_history_to_booked_swimmers_and_available_instructors(
    tmp_path, monkeypatch, with_current_relationships,
):
    services, client, _ = ready_run(tmp_path, monkeypatch)
    history = tmp_path / "history.csv"
    history.write_text(
        HEADER.strip() + ",history_version,evidence,slot_start,role\n" + "".join(
            f"{sid},{iid},Fall,,1,actual,2026-06-29T09:00,regular\n" for sid, iid in [
                *([("00101", "00302"), ("00102", "00302")] if with_current_relationships else [("00101", "00999")]),
                ("101", "00302"), ("00999", "00302"), ("00888", "00999")]),
        encoding="utf-8",
    )
    services.state.settings["last_selected_files"]["historical_pairings"] = str(history)

    result = client.post("/api/generate", json={"assignment_choice": "reassign", "history_source": "csv"})
    assert result.status_code == 200, result.text
    eligible_history = Path(services.state.last_job_dir) / "history_eligible.csv"
    assert eligible_history.read_text(encoding="utf-8") == HEADER + (
        "00101,00302,Fall,1\n00102,00302,Fall,1\n" if with_current_relationships else "")
    match, = result.json()["matches"]
    assert match["match_type"] == ("continuity" if with_current_relationships else "compatibility")


@pytest.mark.parametrize("endpoint", ["pick_file", "reset_file", "clear_file"])
@pytest.mark.parametrize("purpose", ["classes", "swimmers"])
def test_file_selection_history_side_effects(tmp_path, endpoint, purpose):
    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services))
    imported = store(client, PAIRS + "00101,00301,Other,1\n")
    assert imported.status_code == 200
    session_ids = sorted(imported.json()["ids"])
    assert len(session_ids) == 2
    settings = services.state.settings
    settings["deselected_session_ids"] = session_ids[:1]
    history = tmp_path / "history.csv"
    history.write_text(PAIRS, encoding="utf-8")
    settings["last_selected_files"]["historical_pairings"] = str(history)

    payload = {"purpose": purpose}
    if endpoint == "pick_file":
        selected = tmp_path / f"{purpose}.csv"
        selected.write_text("id\n1\n", encoding="utf-8")
        payload["selected_path"] = str(selected)
    result = client.post(f"/api/{endpoint}", json=payload)

    assert result.json() == {"ok": True}
    assert settings["last_selected_files"]["historical_pairings"] == ("" if purpose == "classes" else str(history))
    expected_exclusions = session_ids if purpose == "classes" and endpoint == "pick_file" else session_ids[:1]
    assert sorted(settings["deselected_session_ids"]) == expected_exclusions
    # The change must also be saved, so a restart doesn't bring back old history.
    saved = json.loads(services.paths.settings_path.read_text(encoding="utf-8"))
    assert saved["last_selected_files"]["historical_pairings"] == settings["last_selected_files"]["historical_pairings"]
    assert sorted(saved["deselected_session_ids"]) == expected_exclusions


@pytest.mark.parametrize(
    "source, ids",
    [
        ("database", [999]),
        ("database", [True]),
        ("database", "1"),
        ("database", [0]),
        ("unknown", []),
        ("database", [1, 1]),
    ],
)
def test_bad_selection_rejected(tmp_path, monkeypatch, source, ids):
    services, client, _ = ready_run(tmp_path, monkeypatch)
    r = client.post(
        "/api/generate",
        json={
            "assignment_choice": "reassign",
            "history_source": source,
            "selected_session_ids": ids,
        },
    )
    assert r.status_code in (400, 422)
    assert not services.state.last_job_dir


def test_database_read_failure_is_actionable(tmp_path, monkeypatch):
    services, client, _ = ready_run(tmp_path, monkeypatch)

    def unavailable(ids):
        raise sqlite3.OperationalError("private database detail")

    monkeypatch.setattr(services.repository, "history_snapshot", unavailable)
    result = client.post(
        "/api/generate",
        json={"history_source": "database", "selected_session_ids": [1]},
    )
    assert result.status_code == 400
    assert "history database" in result.json()["error"]
    assert "private" not in result.text


def test_full_fixture_csv_and_database_agree_with_partial_pairs(tmp_path, monkeypatch):
    from backend.tests.test_synthetic_acceptance import _app
    from data_generation.acceptance_fixtures import generate
    from data_generation.reconcile_fixed_roster import reconcile

    monkeypatch.setattr(server, "GENERATE_RATE_LIMIT_SECONDS", 0)
    root = tmp_path / "synthetic"
    generate(root)
    client, services = _app(root, saved=True, classes="keep.csv")
    original = services.repository.load_historical_pairings_csv()
    reductions = []
    for mode in ("csv", "database"):
        result = client.post(
            "/api/generate",
            json={
                "history_source": mode,
                "selected_session_ids": [1, 2, 3, 4],
                "assignment_choice": "keep",
            },
        )
        assert result.status_code == 200, result.text
        job = Path(services.state.last_job_dir)
        reconcile(root, job, classes="keep.csv", payload=result.json())
        reductions.append((job / "historical_pairings_current.csv").read_bytes())
        assert any(m["match_type"] == "continuity" for m in result.json()["matches"])
    assert reductions[0] == reductions[1]
    assert services.repository.load_historical_pairings_csv() == original


def test_session_order_survives_review_and_recovery(tmp_path, monkeypatch):
    services, client, _ = ready_run(tmp_path, monkeypatch)
    imported = store(client, PAIRS + "00101,00302,Winter,2\n")
    assert imported.status_code == 200
    ids = sorted(imported.json()["ids"])
    assert len(ids) == 2
    before = services.repository.load_historical_pairings_csv()
    settings = services.paths.settings_path.read_bytes()

    def generate(selection, **options):
        return client.post(
            "/api/generate",
            json={
                "history_source": "database",
                "selected_session_ids": selection,
                **options,
            },
        )

    for invalid in (None, [ids[0], ids[0]], [ids[0], True]):
        response = generate(invalid)
        assert response.status_code == 400
        assert "selected_session_ids" in response.json()["error"]
    assert not list(services.paths.jobs_dir.glob("job_*"))

    review = generate(ids[::-1])
    assert review.status_code == 409
    result = generate(
        ids,
        assignment_choice="reassign",
        assignment_fingerprint=review.json()["assignment_fingerprint"],
    )
    assert result.status_code == 200, result.text
    assert result.json()["history"]["session_ids"] == ids
    job = Path(services.state.last_job_dir)
    assert backups(job)["00101"] == {"00302": 9}
    assert services.paths.settings_path.read_bytes() == settings

    def reopen():
        restarted = server.create_application_services(paths=services.paths)
        assert restarted.repository.load_historical_pairings_csv() == before
        assert restarted.state.settings["last_selected_files"] == json.loads(settings)[
            "last_selected_files"
        ]
        latest = TestClient(server.create_app(restarted)).get("/api/latest_generation_result")
        assert latest.status_code == 200
        return latest.json()

    assert reopen()["history"] == result.json()["history"]
    path = job / "result.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    del payload["unassigned"]
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert reopen() == {"ok": True, "has_result": False}


def test_versioned_evidence_round_trip(tmp_path, monkeypatch):
    services, client, _ = ready_run(tmp_path, monkeypatch)
    path = Path(__file__).parent / "fixtures/teaching_history_v1.csv"
    services.state.settings["last_selected_files"]["historical_pairings"] = str(path)
    for attempt in range(2):
        result = store(client, path.read_text()).json()
        assert result["imported"] == (2 if not attempt else 0)
    for source in ("csv", "database", "none"):
        response = client.post("/api/generate", json=dict(
            history_source=source, selected_session_ids=result["ids"], assignment_choice="reassign"))
        assert response.status_code == 200, response.text
        job = Path(services.state.last_job_dir)
        details = json.loads((job / "history_evidence.json").read_text())
        if source == "none":
            assert not details
            assert any("unavailable" in w for w in response.json()["warnings"])
        else:
            assert details["00101"]["counts"] == {"actual": 3}
            assert response.json()["matches"][0]["match_type"] == "continuity"


@pytest.mark.parametrize("kind", ["enrollment", "unsupported"])
def test_unverified_history_is_flagged(tmp_path, monkeypatch, kind):
    services, client, _ = ready_run(tmp_path, monkeypatch)
    path = tmp_path / "history.csv"
    path.write_text("swimmer_id,instructor_id,session,history_version,evidence\n"
                    f"00101,00302,A,1,{kind}\n")
    services.state.settings["last_selected_files"]["historical_pairings"] = str(path)
    result = client.post("/api/generate", json={"assignment_choice": "reassign", "history_source": "csv"})
    match, = result.json()["matches"]
    assert "insufficient_teaching_history" in match["flag_codes"]
    assert match["match_type"] == "compatibility"


def test_stored_events_across_incremental_imports_and_renames(tmp_path):
    from backend.history_reduction import reduce_database_history

    db.init_db(tmp_path / "events.db")
    source = (Path(__file__).parent / "fixtures/teaching_history_v1.csv").read_text().splitlines()
    for event in source[1:]:
        db.import_history_csv(source[0] + "\n" + event + "\n")
    session, = db.list_sessions()
    db.rename_session(session["id"], "Renamed")
    text, _ = db.history_snapshot([session["id"]])
    details = {}
    _, reviews = reduce_database_history(text, details=details)
    assert not reviews and details["00101"]["counts"] == {"actual": 3}
    assert {row["session"] for row in csv.DictReader(io.StringIO(text))} == {"Renamed"}


def test_unordered_history_across_sources_retains_alternatives(tmp_path, monkeypatch):
    services, client, _ = ready_run(tmp_path, monkeypatch)
    path = tmp_path / "prior.csv"
    text = HEADER + "00101,00302,Fall,20\n00101,00301,Spring,4\n"
    path.write_text(text)
    ids = store(client, text).json()["ids"]
    services.state.settings["last_selected_files"]["historical_pairings"] = str(path)
    for source in ("csv", "database"):
        response = client.post("/api/generate", json=dict(
            history_source=source, selected_session_ids=ids, assignment_choice="reassign"))
        assert response.status_code == 200, response.text
        match, = response.json()["matches"]
        # Nobody is protected. The past instructor with the most lessons is the backup.
        assert (match["match_type"], match["instructor_id"]) == ("continuity", "00302")
        assert "ambiguous_teaching_history" in match["flag_codes"]
        assert match["familiar_instructors"]["00101"] == ["00301", "00302"]


def test_v7_upgrade_preserves_counts_and_distinguishes_legacy_origins(tmp_path):
    path = tmp_path / "v7.db"
    with sqlite3.connect(path) as con:
        for step in db._MIGRATIONS[:7]:
            step(con)
        con.execute("PRAGMA user_version=7")
        con.execute("INSERT INTO sessions(id,label,imported_at) VALUES(1,'Prior','synthetic')")
        con.executemany(
            "INSERT INTO pairings(session_id,swimmer_id,instructor_id,num_sessions,source) "
            "VALUES(1,?,'003',?,?)",
            [("01", 7, "history_csv"), ("02", 1, "jackrabbit_import"), ("03", 1, "solver")],
        )
    db.init_db(path)
    db.init_db(path)
    text, _ = db.history_snapshot([1])
    rows = {row["swimmer_id"]: row for row in csv.DictReader(io.StringIO(text))}
    assert set(rows) == {"01", "02"}
    assert rows["01"]["num_sessions"] == "7" and rows["01"]["evidence"] == "reported"
    assert rows["02"]["num_sessions"] == "" and rows["02"]["evidence"] == "enrollment"
    with sqlite3.connect(path) as con:
        assert con.execute("SELECT count(*) FROM pairings").fetchone()[0] == 3
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []
