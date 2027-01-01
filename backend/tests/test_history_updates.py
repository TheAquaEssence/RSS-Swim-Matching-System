"""Confirmed history updates: duplicates, conflicts, provenance, rollback and selected corrections."""

import json
import sqlite3
from contextlib import closing

import pytest

from backend import db
from backend.history_reduction import UNDATED, reduce_database_history
from backend import server
from backend.tests.roster_support import _test_services
from fastapi.testclient import TestClient

HEADER = "swimmer_id,instructor_id,session,num_sessions\n"
A, B = "01000000", "01001000"


@pytest.fixture
def client(tmp_path):
    return TestClient(server.create_app(_test_services(tmp_path)))


EVENTS = "swimmer_id,instructor_id,session,num_sessions,history_version,evidence,slot_start,role,class_id\n"


def event(sid, iid, start, term="Fall", kind="actual", role="regular"):
    return f"{sid},{iid},{term},,1,{kind},{start},{role},\n"


def look(text, **decisions):
    return db.preview_history_csv(text, decisions)


def stored():
    with closing(sqlite3.connect(db._db_path)) as con:
        return con.execute("SELECT * FROM pairings ORDER BY id").fetchall()


def used(text=None):
    details: dict = {}
    _, reviews = reduce_database_history(text or db.load_historical_pairings_csv(), details=details)
    return details, reviews


def backup(text=None):
    """A count without dates protects nobody, so it is kept for a backup."""
    details = used(text)[0][A]
    assert "instructor_id" not in details
    return details["backups"]["00302"]["counts"]


def test_conflicts_are_shown_and_only_chosen_values_change(client):
    db.import_history_csv(HEADER + f"{A},00302,Fall,7\n{B},00302,Fall,3\n")
    text = HEADER + f"{A},00302,Fall,9\n{B},00302,Fall,4\n{A},00302,Winter,2\n01002000,00301,Fall,1\n{A},00302,Winter,2\n"
    first, winter, second, new = outcomes = look(text)
    assert [o["status"] for o in outcomes] == ["conflict", "new", "conflict", "new"]
    assert (first["stored"], first["incoming"], first["origin"]) == ("7 reported lessons", "9 reported lessons", "history_csv")
    before = stored()
    assert look(text) == outcomes and stored() == before
    # Without choices nothing is saved. With them, the undecided count stays stored.
    form = {"file": ("h.csv", text)}
    assert client.post("/api/history/import", files=form).status_code == 409 and stored() == before
    body = {"decisions": json.dumps({first["id"]: "incoming"})}
    result = client.post("/api/history/import", files=form, data=body).json()
    assert result["ok"] and result["imported"] == 3 and result["unresolved"] == 1
    current = db.load_historical_pairings_csv()
    assert f"{A},00302,Fall,9" in current and f"{B},00302,Fall,3" in current
    # Retrying the same request adds nothing.
    after = stored()
    assert client.post("/api/history/import", files=form, data=body).json()["imported"] == 0 and stored() == after
    assert client.post("/api/history/import", files=form, data={"decisions": '{"a": "sum"}'}).status_code == 400


def test_archive_link_and_confirmed_count_stay_separate(client):
    link = f"swimmer_id,instructor_id,session,class_id,status\n{A},00302,Fall,00201,archived\n"
    db.import_jackrabbit_pairings_csv(link)
    assert used()[0][A] == {"familiar": []} and "Insufficient" in used()[1][A]
    db.import_history_csv(HEADER + f"{A},00302,Fall,6\n", origin="staff")
    text = db.load_historical_pairings_csv()
    assert "enrollment" in text and "reported" in text
    # The link adds no lesson, and importing it again never disturbs the count.
    assert backup(text) == {"reported": 6} and used(text)[1] == {A: UNDATED}
    before = stored()
    assert db.import_jackrabbit_pairings_csv(link)["imported"] == 0 and stored() == before
    db.import_jackrabbit_pairings_csv(link.replace("00201", "00202"))
    outcome, = look(HEADER + f"{A},00302,Fall,5\n")
    assert outcome["status"] == "conflict" and outcome["origin"] == "staff" and outcome["verified"]


def test_replacing_a_verified_count_drops_its_verification(client):
    db.import_history_csv(HEADER + f"{A},00302,Fall,6\n", origin="staff", imported_by="Synthetic staff")
    text = HEADER + f"{A},00302,Fall,5\n"
    conflict, = look(text)
    db.import_history_csv(text, decisions={conflict["id"]: "stored"})
    assert look(text)[0]["verified"]
    assert db.import_history_csv(text, decisions={conflict["id"]: "incoming"})["unresolved"] == 1
    assert look(text)[0]["verified"]
    db.import_history_csv(text, decisions={conflict["id"]: "confirm_verified"})
    assert look(text)[0]["status"] == "duplicate"
    other, = look(HEADER + f"{A},00302,Fall,8\n")
    assert not other["verified"] and other["origin"] == "history_csv"


def test_dated_lessons_add_only_distinct_events(client):
    first = EVENTS + event(A, "00302", "2026-09-07T09:00")
    db.import_history_csv(first)
    more = first + event(A, "00302", "2026-09-14T09:00")
    assert [o["status"] for o in look(more)] == ["added"]
    db.import_history_csv(more)
    assert db.import_history_csv(more)["imported"] == 0
    assert used()[0][A]["counts"] == {"actual": 2}
    # A total for the same term overlaps those lessons. It is never added to them.
    total = HEADER + f"{A},00302,Fall,12\n"
    clash, = look(total)
    assert (clash["kind"], clash["stored"], clash["incoming"]) == ("measure", "2 dated actual lessons", "12 reported lessons")
    db.import_history_csv(total, decisions={})
    assert used()[0][A]["counts"] == {"actual": 2}
    db.import_history_csv(total, decisions={clash["id"]: "incoming"})
    assert backup() == {"reported": 12}
    back, = look(more)
    assert back["kind"] == "measure" and back["incoming"] == "2 dated actual lessons"


@pytest.mark.parametrize("choice,winner", [(None, "00302"), ("stored", "00302"), ("incoming", "00301")])
def test_conflicting_sessions_need_a_choice(client, choice, winner):
    db.import_history_csv(EVENTS + event(A, "00302", "2026-09-07T09:00"))
    rival = EVENTS + event(A, "00301", "2026-09-07T09:00")
    clash, = look(rival)
    assert clash["kind"] == "event" and "00302" in clash["stored"] and "00301" in clash["incoming"]
    db.import_history_csv(rival, decisions={clash["id"]: choice} if choice else {})
    details, reviews = used()
    assert details[A]["instructor_id"] == winner and not reviews
    assert len(stored()) == 1


def test_failed_update_changes_nothing(client, monkeypatch):
    db.import_history_csv(HEADER + f"{A},00302,Fall,7\n")
    before = stored()

    def broken(events):
        raise sqlite3.OperationalError("synthetic failure")

    text = HEADER + f"{A},00302,Winter,1\n{B},00302,Winter,1\n"
    with monkeypatch.context() as patch:
        calls = iter([(1, None)])
        patch.setattr(db, "columns", lambda events: next(calls, None) or broken(events))
        with pytest.raises(sqlite3.OperationalError):
            db.import_history_csv(text)
    assert stored() == before and [s["label"] for s in db.list_sessions()] == ["Fall"]


def test_supplied_history_does_not_revive_a_proposal(client):
    db.save_session_pairings([dict(swimmer_1_id=A, instructor_id="00302", class_id="1")], "Fall")
    assert [o["status"] for o in look(HEADER + f"{A},00302,Fall,2\n")] == ["new"]
    db.import_history_csv(HEADER + f"{A},00302,Fall,2\n")
    text, _ = db.history_snapshot()
    assert backup(text) == {"reported": 2}


def test_upgrade_adds_origins_without_changing_records(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    with monkeypatch.context() as patch:
        patch.setattr(db, "CURRENT_SCHEMA_VERSION", 9)
        db.init_db(path)
        with closing(sqlite3.connect(path)) as con, con:
            con.execute("INSERT INTO sessions(id,label,imported_at) VALUES(1,'Old','unknown')")
            con.execute("INSERT INTO pairings(session_id,swimmer_id,instructor_id,num_sessions,source) VALUES(1,'01','02',7,'history_csv')")
            before = con.execute("SELECT * FROM pairings").fetchone()
    db.init_db(path)
    after, = stored()
    assert after[:len(before)] == before and set(after[len(before):]) == {None}
    assert look(HEADER + "01,02,Old,7\n")[0]["status"] == "duplicate"
    assert look(HEADER + "01,02,Old,8\n")[0]["origin"] == "history_csv"


def test_bulk_and_stale_choices_cannot_replace_verified_counts(client):
    db.import_history_csv(HEADER + f"{A},00302,Fall,6\n{B},00302,Fall,3\n")
    text = HEADER + f"{A},00302,Fall,5\n{B},00302,Fall,8\n"
    stale, _ = look(text)
    # A staff correction and reversal restore the displayed number with new provenance.
    for value in (7, 6):
        change = HEADER + f"{A},00302,Fall,{value}\n"
        row, = look(change)
        db.import_history_csv(change, origin="staff", decisions={
            row["id"]: "confirm_verified" if row["verified"] else "incoming"})
    verified, ordinary = look(text)
    assert verified["verified"] and verified["id"] != stale["id"]

    def save(decisions):
        return client.post("/api/history/import", files={"file": ("h.csv", text)},
                           data={"decisions": json.dumps(decisions)}).json()

    result = save({row["id"]: "incoming" for row in (stale, verified, ordinary)})
    assert result["unresolved"] == result["imported"] == 1
    assert [row["status"] for row in look(text)] == ["conflict", "duplicate"]
    assert save({verified["id"]: "confirm_verified"})["imported"] == 1


def test_keeping_a_rival_event_does_not_delete_the_verified_count(client):
    db.import_history_csv(HEADER + f"{A},00302,Fall,6\n", origin="staff")
    db.import_history_csv(EVENTS + event(A, "00301", "2026-09-07T09:00"))
    text = EVENTS + event(A, "00302", "2026-09-07T09:00")
    measure, = look(text)
    before = stored()
    result = db.import_history_csv(text, decisions={measure["id"]: "confirm_verified"})
    assert result["unresolved"] == 1 and stored() == before


def test_legacy_proposal_cannot_replace_saved_teaching(client):
    db.import_history_csv(HEADER + f"{A},00302,Fall,6\n", origin="staff")
    before = stored()
    with pytest.raises(db.HistoryConflict):
        db.save_session_pairings([], "Fall")
    assert stored() == before
