"""Synthetic migration and transaction checks for saved assessments."""

import sqlite3
from contextlib import closing

import pytest

from backend import assessment_store as store
from backend import db


def test_failed_save_leaves_every_version_unchanged(tmp_path):
    db.init_db(tmp_path / "assessments.db")
    good = dict(swimmer_id="000101", swimmer_type_id="1", assessment_date="", origin="manual")
    store.save([good])
    before = store.versions("000101")
    with pytest.raises(sqlite3.IntegrityError):
        store.save([dict(good, swimmer_type_id="2"), dict(good, swimmer_id="000102", swimmer_type_id=None)])
    with pytest.raises(ValueError, match="Preview the file again"):
        store.save([dict(good, swimmer_type_id="2")], expected={"000101": 999})
    assert store.versions("000101") == before and store.versions("000102") == []


def test_migration_adds_an_empty_store_and_rolls_back_on_failure(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    with monkeypatch.context() as patch:
        patch.setattr(db, "CURRENT_SCHEMA_VERSION", 8)
        db.init_db(path)
        with closing(sqlite3.connect(path)) as con, con:
            con.execute("INSERT INTO instructors (instructor_id, first_name) VALUES ('007', 'Synthetic')")

    def broken(con):
        db._migration_9_swimmer_assessments(con)
        raise RuntimeError("synthetic failure")

    with monkeypatch.context() as patch:
        patch.setattr(db, "_MIGRATIONS", (*db._MIGRATIONS[:8], broken))
        with pytest.raises(RuntimeError):
            db.init_db(path)
    with closing(sqlite3.connect(path)) as con:
        assert con.execute("PRAGMA user_version").fetchone()[0] == 8
        assert not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'swimmer_assessments'").fetchall()
    db.init_db(path)
    assert db.get_instructor("007") and store.latest() == {}
