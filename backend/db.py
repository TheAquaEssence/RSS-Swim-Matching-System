"""Persistent SQLite store for instructors and historical pairings.

Schema:
  instructors — one row per active instructor (keyed by Jackrabbit Staff ID)
  sessions    — one row per solver run or Jackrabbit import
  pairings    — one row per swimmer↔instructor pairing

The solver still receives flat CSVs as input; this module acts as the
persistence and accumulation layer.
"""
from __future__ import annotations

import csv
import difflib
import io
import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from backend.edit_versions import StaleEdit, digest, require_current
from backend.history_reduction import (
    HistoryConflict, enrollment_rows, excluded_rows, history_csv, history_records, link_problems, numbered_rows,
)
from backend.history_update import columns, plan, stored_events
from backend.instructor_source_schema import validate_trait_changes
from core.instructor_profile import is_placeholder
from core.roster_scope import validate_csv_shape


_INITIAL_SCHEMA = """
CREATE TABLE IF NOT EXISTS instructors (
    instructor_id        TEXT    PRIMARY KEY,
    first_name           TEXT    NOT NULL,
    last_name            TEXT    NOT NULL DEFAULT '',
    primary_color_id     INTEGER,
    secondary_color_id   INTEGER,
    primary_style_id     INTEGER,
    secondary_style_id   INTEGER,
    is_team_captain      INTEGER NOT NULL DEFAULT 0,
    can_teach_babies     INTEGER NOT NULL DEFAULT 0,
    can_teach_adults     INTEGER NOT NULL DEFAULT 0,
    can_teach_adapted    INTEGER NOT NULL DEFAULT 0,
    used_default_profile INTEGER NOT NULL DEFAULT 1,
    profile_source       INTEGER NOT NULL DEFAULT 1,
    updated_at           TEXT
);

CREATE TABLE IF NOT EXISTS sessions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    label       TEXT    NOT NULL,
    imported_at TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS pairings (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id    INTEGER NOT NULL REFERENCES sessions(id),
    swimmer_id    TEXT    NOT NULL,
    instructor_id TEXT    NOT NULL,
    class_id       TEXT,
    class_slot    TEXT,
    source        TEXT    NOT NULL DEFAULT 'solver'
);

CREATE TABLE IF NOT EXISTS instructor_import_history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    imported_at TEXT    NOT NULL,
    summary     TEXT    NOT NULL,
    snapshot    TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_pairings_swimmer    ON pairings(swimmer_id);
CREATE INDEX IF NOT EXISTS idx_pairings_instructor ON pairings(instructor_id);
CREATE INDEX IF NOT EXISTS idx_pairings_session    ON pairings(session_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_pairings_unique
    ON pairings(session_id, swimmer_id, instructor_id);
"""

# Columns the caller is allowed to update via update_instructor()
_INSTRUCTOR_EDITABLE = frozenset({
    "first_name", "last_name",
    "primary_color_id", "secondary_color_id",
    "primary_style_id", "secondary_style_id",
    "is_team_captain", "can_teach_babies", "can_teach_adults", "can_teach_adapted",
})

# All four profile fields must be non-null/non-empty for profile to be complete
_PROFILE_FIELDS = ("primary_color_id", "secondary_color_id", "primary_style_id", "secondary_style_id")

_HISTORICAL_PAIRINGS_HEADERS = ["swimmer_id", "instructor_id", "session", "num_sessions"]

_db_lock = threading.Lock()
_db_path: Optional[Path] = None


class DatabaseSchemaVersionError(RuntimeError):
    """Raised when a database was created by a newer application version."""


def _execute_sql_script(con: sqlite3.Connection, script: str) -> None:
    """Execute this module's static DDL without ``executescript`` auto-commits."""
    for statement in script.split(";"):
        if statement.strip():
            con.execute(statement)


def _migration_1_initial_schema(con: sqlite3.Connection) -> None:
    """Create the original, pre-attribution schema."""
    _execute_sql_script(con, _INITIAL_SCHEMA)


def _add_column_if_missing(
    con: sqlite3.Connection, table: str, column: str, declaration: str
) -> None:
    columns = {row[1] for row in con.execute(f"PRAGMA table_info({table})")}
    if column not in columns:
        con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")


def _migration_2_operator_attribution(con: sqlite3.Connection) -> None:
    """Add optional operator attribution to persisted edits and imports."""
    for table, column, declaration in (
        ("instructors", "updated_by", "TEXT"),
        ("sessions", "imported_by", "TEXT"),
        ("instructor_import_history", "imported_by", "TEXT"),
    ):
        _add_column_if_missing(con, table, column, declaration)


def _migration_3_pairing_ids_as_text(con: sqlite3.Connection) -> None:
    """Preserve external xIDs, including leading zeroes, in pairing history."""

    column_types = {
        row[1]: str(row[2]).upper()
        for row in con.execute("PRAGMA table_info(pairings)")
    }
    if (
        column_types.get("swimmer_id") == "TEXT"
        and column_types.get("instructor_id") == "TEXT"
        and column_types.get("class_id") == "TEXT"
    ):
        return

    con.execute(
        """
        CREATE TABLE pairings_text_ids (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id    INTEGER NOT NULL REFERENCES sessions(id),
            swimmer_id    TEXT    NOT NULL,
            instructor_id TEXT    NOT NULL,
            class_id       TEXT,
            class_slot    TEXT,
            source        TEXT    NOT NULL DEFAULT 'solver'
        )
        """
    )
    con.execute(
        """
        INSERT INTO pairings_text_ids
            (id, session_id, swimmer_id, instructor_id, class_id, class_slot, source)
        SELECT id, session_id, CAST(swimmer_id AS TEXT), CAST(instructor_id AS TEXT),
               NULL, class_slot, source
        FROM pairings
        """
    )
    con.execute("DROP TABLE pairings")
    con.execute("ALTER TABLE pairings_text_ids RENAME TO pairings")
    con.execute("CREATE INDEX idx_pairings_swimmer ON pairings(swimmer_id)")
    con.execute("CREATE INDEX idx_pairings_instructor ON pairings(instructor_id)")
    con.execute("CREATE INDEX idx_pairings_session ON pairings(session_id)")
    con.execute(
        "CREATE UNIQUE INDEX idx_pairings_unique "
        "ON pairings(session_id, swimmer_id, instructor_id)"
    )


def _migration_4_history_counts(con: sqlite3.Connection) -> None:
    # A legacy pairing represents one stored observation. Preserve its source.
    _add_column_if_missing(con, "pairings", "num_sessions", "INTEGER NOT NULL DEFAULT 1 CHECK(num_sessions > 0)")


def _migration_5_bundle_recovery(con: sqlite3.Connection) -> None:
    con.execute("""CREATE TABLE bundle_recovery (
        id INTEGER PRIMARY KEY CHECK(id=1), target TEXT NOT NULL, previous TEXT NOT NULL
    )""")


def _migration_6_unknown_qualifications(con: sqlite3.Connection) -> None:
    """Let a teaching qualification be unknown instead of an unconfirmed No.

    Earlier versions stored a placeholder value for every unconfirmed
    qualification, so an incomplete profile cannot show which values staff
    supplied. Those values become NULL. Complete profiles keep theirs.
    """
    con.execute(
        """
        CREATE TABLE instructors_nullable (
            instructor_id        TEXT    PRIMARY KEY,
            first_name           TEXT    NOT NULL,
            last_name            TEXT    NOT NULL DEFAULT '',
            primary_color_id     INTEGER,
            secondary_color_id   INTEGER,
            primary_style_id     INTEGER,
            secondary_style_id   INTEGER,
            is_team_captain      INTEGER NOT NULL DEFAULT 0,
            can_teach_babies     INTEGER,
            can_teach_adults     INTEGER,
            can_teach_adapted    INTEGER,
            used_default_profile INTEGER NOT NULL DEFAULT 1,
            profile_source       INTEGER NOT NULL DEFAULT 1,
            updated_at           TEXT,
            updated_by           TEXT
        )
        """
    )
    confirmed = (
        "profile_source = 0 AND used_default_profile = 0 AND can_teach_babies IN (0, 1) "
        "AND can_teach_adults IN (0, 1) AND can_teach_adapted IN (0, 1)"
    )
    con.execute(
        f"""
        INSERT INTO instructors_nullable
        SELECT instructor_id, first_name, last_name,
               primary_color_id, secondary_color_id, primary_style_id, secondary_style_id,
               is_team_captain,
               CASE WHEN {confirmed} THEN can_teach_babies END,
               CASE WHEN {confirmed} THEN can_teach_adults END,
               CASE WHEN {confirmed} THEN can_teach_adapted END,
               CASE WHEN {confirmed} THEN 0 ELSE 1 END,
               CASE WHEN {confirmed} THEN 0 ELSE 1 END,
               updated_at, updated_by
        FROM instructors
        """
    )
    con.execute("DROP TABLE instructors")
    con.execute("ALTER TABLE instructors_nullable RENAME TO instructors")

    # Undo restores these rows, so it must not bring the placeholders back.
    for history_id, text in con.execute("SELECT id, snapshot FROM instructor_import_history").fetchall():
        snapshot = json.loads(text)
        for row in snapshot.get("previous_rows", []):
            if (row.get("profile_source") or row.get("used_default_profile")
                    or any(row.get(f) not in (0, 1) for f in _QUALIFICATIONS)):
                row.update(dict.fromkeys(_QUALIFICATIONS), used_default_profile=1, profile_source=1)
        con.execute(
            "UPDATE instructor_import_history SET snapshot = ? WHERE id = ?",
            (json.dumps(snapshot), history_id),
        )


def _migration_7_instructor_trait_ids_as_text(con: sqlite3.Connection) -> None:
    """Preserve leading zeroes and text IDs in saved instructor traits."""
    con.execute(
        """
        CREATE TABLE instructors_text_traits (
            instructor_id        TEXT PRIMARY KEY,
            first_name           TEXT NOT NULL,
            last_name            TEXT NOT NULL DEFAULT '',
            primary_color_id     TEXT,
            secondary_color_id   TEXT,
            primary_style_id     TEXT,
            secondary_style_id   TEXT,
            is_team_captain      INTEGER NOT NULL DEFAULT 0,
            can_teach_babies     INTEGER,
            can_teach_adults     INTEGER,
            can_teach_adapted    INTEGER,
            used_default_profile INTEGER NOT NULL DEFAULT 1,
            profile_source       INTEGER NOT NULL DEFAULT 1,
            updated_at           TEXT,
            updated_by           TEXT
        )
        """
    )
    con.execute(
        """
        INSERT INTO instructors_text_traits
        SELECT instructor_id, first_name, last_name,
               primary_color_id, secondary_color_id, primary_style_id, secondary_style_id,
               is_team_captain, can_teach_babies, can_teach_adults, can_teach_adapted,
               used_default_profile, profile_source, updated_at, updated_by
        FROM instructors
        """
    )
    con.execute("DROP TABLE instructors")
    con.execute("ALTER TABLE instructors_text_traits RENAME TO instructors")


def _migration_8_history_evidence(con: sqlite3.Connection) -> None:
    # Preserve imported counts. New enrollment, event and proposal records
    # have no aggregate count, so remove the old implicit count of one.
    con.execute("ALTER TABLE pairings RENAME COLUMN num_sessions TO legacy_count")
    con.execute("ALTER TABLE pairings ADD COLUMN num_sessions INTEGER CHECK(num_sessions > 0)")
    con.execute("UPDATE pairings SET num_sessions=legacy_count")
    con.execute("ALTER TABLE pairings DROP COLUMN legacy_count")
    con.execute("ALTER TABLE pairings ADD COLUMN evidence TEXT")


def _migration_9_swimmer_assessments(con: sqlite3.Connection) -> None:
    """Keep every confirmed assessment version. At most one per swimmer is in use."""
    _execute_sql_script(con, """
        CREATE TABLE swimmer_assessments (
            assessment_id   INTEGER PRIMARY KEY AUTOINCREMENT,
            swimmer_id      TEXT NOT NULL,
            swimmer_type_id TEXT NOT NULL,
            assessment_date TEXT,
            updated_at      TEXT NOT NULL,
            updated_by      TEXT,
            origin          TEXT NOT NULL,
            active          INTEGER NOT NULL CHECK (active IN (0, 1))
        );
        CREATE UNIQUE INDEX one_active_assessment ON swimmer_assessments (swimmer_id) WHERE active = 1;
        CREATE INDEX assessment_versions ON swimmer_assessments (swimmer_id, assessment_id)
    """)


def _migration_10_history_origins(con: sqlite3.Connection) -> None:
    """Record where a lesson count came from and when staff verified it."""
    for column in ("count_origin", "verified_by", "verified_at"):
        _add_column_if_missing(con, "pairings", column, "TEXT")


# Position in this tuple is the schema version. Never reorder or rewrite a
# released migration; append a new callable and increment the version instead.
_MIGRATIONS = (
    _migration_1_initial_schema,
    _migration_2_operator_attribution,
    _migration_3_pairing_ids_as_text,
    _migration_4_history_counts,
    _migration_5_bundle_recovery,
    _migration_6_unknown_qualifications,
    _migration_7_instructor_trait_ids_as_text,
    _migration_8_history_evidence,
    _migration_9_swimmer_assessments,
    _migration_10_history_origins,
)
CURRENT_SCHEMA_VERSION = len(_MIGRATIONS)


def init_db(path: Path) -> None:
    """Upgrade ``path`` to the current schema and select it for this process.

    Version zero represents both a new SQLite file and databases created
    before explicit schema versioning. Each migration commits independently,
    so a failed step rolls back and startup can safely retry it. A database
    from a newer application is rejected without modification.
    """
    global _db_path
    path.parent.mkdir(parents=True, exist_ok=True)
    with _db_lock, closing(sqlite3.connect(str(path), check_same_thread=False)) as con:
        con.execute("PRAGMA foreign_keys = ON")
        current_version = int(con.execute("PRAGMA user_version").fetchone()[0])
        if current_version > CURRENT_SCHEMA_VERSION:
            raise DatabaseSchemaVersionError(
                "Database schema version "
                f"{current_version} is newer than this application supports "
                f"({CURRENT_SCHEMA_VERSION}). Install a compatible newer version "
                "of Aqua Essence; the database was not modified."
            )

        for target_version in range(current_version + 1, CURRENT_SCHEMA_VERSION + 1):
            try:
                con.execute("BEGIN IMMEDIATE")
                _MIGRATIONS[target_version - 1](con)
                con.execute(f"PRAGMA user_version = {target_version}")
                con.commit()
            except Exception:
                con.rollback()
                raise

    _db_path = path


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    """Commit or roll back before releasing the database file handle."""
    if _db_path is None:
        raise RuntimeError("db.init_db() has not been called")
    with closing(sqlite3.connect(str(_db_path), check_same_thread=False)) as con, con:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        yield con


def save_session_pairings(
    matches: list[dict],
    label: str,
    source: str = "solver",
    imported_by: Optional[str] = None,
) -> int:
    """Persist a list of match dicts as a session.

    Reuses an existing session by label (replacing its pairings) so that
    re-running the solver with the same label doesn't accumulate duplicate
    sessions — consistent with the Jackrabbit import path.

    Handles both individual matches (swimmer_id) and pair matches
    (swimmer_1_id / swimmer_2_id).

    Returns the session_id.
    """
    now = datetime.now(timezone.utc).isoformat()
    rows: list[tuple] = []

    for m in matches:
        instr_id = m.get("instructor_id")
        if not instr_id:
            continue
        class_slot = m.get("class_slot") or m.get("day_of_week") or None
        class_id = str(m.get("class_id", "")).strip() or None

        s1 = m.get("swimmer_id") or m.get("swimmer_1_id")
        if s1:
            rows.append((str(s1).strip(), str(instr_id).strip(), class_id, class_slot, source))

        s2 = m.get("swimmer_2_id")
        if s2:
            rows.append((str(s2).strip(), str(instr_id).strip(), class_id, class_slot, source))

    with _db_lock, _connect() as con:
        existing = con.execute(
            "SELECT id FROM sessions WHERE label = ?", (label,)
        ).fetchone()
        if existing:
            session_id = existing["id"]
            if con.execute("SELECT 1 FROM pairings WHERE session_id = ? AND "
                           "(source != 'solver' OR evidence IS NOT NULL OR verified_at IS NOT NULL) LIMIT 1",
                           (session_id,)).fetchone():
                raise HistoryConflict("A proposal cannot replace saved teaching history.")
            con.execute("DELETE FROM pairings WHERE session_id = ?", (session_id,))
            con.execute(
                "UPDATE sessions SET imported_at = ?, imported_by = ? WHERE id = ?",
                (now, imported_by, session_id),
            )
        else:
            cur = con.execute(
                "INSERT INTO sessions (label, imported_at, imported_by) VALUES (?, ?, ?)",
                (label, now, imported_by),
            )
            session_id = cur.lastrowid
        con.executemany(
            "INSERT INTO pairings "
            "(session_id, swimmer_id, instructor_id, class_id, class_slot, source) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [
                (session_id, swimmer, instr, class_id, slot, src)
                for swimmer, instr, class_id, slot, src in rows
            ],
        )
        con.commit()

    return session_id


def _history_csv(rows):
    result = []
    extended = False
    for row in rows:
        base = {k: row[k] for k in _HISTORICAL_PAIRINGS_HEADERS[:3]}
        for kind, start, role, cid, count in stored_events(row):
            extended |= kind != "reported"
            result.append(dict(base, history_version="1", evidence=kind, slot_start=start,
                               role=role, class_id=cid, num_sessions=count))
    if not extended:
        result = [{k: row[k] for k in _HISTORICAL_PAIRINGS_HEADERS} for row in result]
    return history_csv(result, extended=extended)


@contextmanager
def generation_read():
    """Exclude concurrent application writes between session and profile reads."""
    with _db_lock:
        yield


def history_snapshot(session_ids: Optional[list[int]] = None):
    """Read membership, provenance and counts in one SQLite statement. ``None`` reads every stored term."""
    if session_ids is not None and not session_ids:
        return _history_csv([]), []
    if not _db_path or not _db_path.is_file():
        raise OSError("History database unavailable")
    chosen = "" if session_ids is None else "WHERE s.id IN (" + ",".join("?" for _ in session_ids) + ")"
    with _connect() as con:
        rows = con.execute(f"""
            SELECT s.id, s.label AS session, p.swimmer_id, p.instructor_id, p.num_sessions, p.source, p.evidence, p.class_id
            FROM sessions s LEFT JOIN pairings p ON s.id=p.session_id
            {chosen} ORDER BY s.id, p.id
        """, session_ids or []).fetchall()
    labels = {row["id"]: row["session"] for row in rows}
    provenance: dict[int, set[str]] = {}
    for row in rows:
        sources = provenance.setdefault(row["id"], set())
        if row["source"]:
            sources.add(row["source"])
    if session_ids is None:
        # A term holding only the app's own proposals is not teaching history.
        provenance = {key: values for key, values in provenance.items() if values - {"solver"}}
    elif set(session_ids) != provenance.keys():
        raise ValueError("A selected history session no longer exists. Refresh sessions and choose again.")
    return _history_csv(row for row in rows if row["source"] and row["source"] != "solver"), [
        {"id": key, "label": labels[key], "sources": sorted(values)} for key, values in provenance.items()
    ]


def load_historical_pairings_csv(
    lookback_sessions: Optional[int] = None,
    session_ids: Optional[list[int]] = None,
) -> str:
    """Export stored counts. Only the administrative export defaults to all rows."""
    if session_ids is not None:
        return history_snapshot(session_ids)[0]
    limit = lookback_sessions if lookback_sessions and lookback_sessions > 0 else -1
    with _connect() as con:
        rows = con.execute("""
            SELECT p.swimmer_id, p.instructor_id, s.label AS session, p.num_sessions, p.source, p.evidence, p.class_id
            FROM pairings p JOIN sessions s ON s.id=p.session_id
            WHERE s.id IN (SELECT id FROM sessions ORDER BY id DESC LIMIT ?)
            ORDER BY p.swimmer_id, s.id, p.instructor_id
        """, (limit,)).fetchall()
    return _history_csv(rows)


def _stored_history(con):
    """Index every stored relationship by swimmer, instructor and term label."""
    stored: dict[tuple, dict] = {}
    for row in con.execute("""
            SELECT p.id, s.label, p.swimmer_id, p.instructor_id, p.num_sessions, p.source, p.evidence, p.class_id,
                   p.count_origin, p.verified_at
            FROM pairings p JOIN sessions s ON s.id=p.session_id ORDER BY p.id"""):
        stored.setdefault((row["swimmer_id"], row["instructor_id"], row["label"]), dict(
            events=stored_events(row), origin=row["count_origin"] or row["source"],
            verified=row["verified_at"] or "", id=row["id"], source=row["source"]))
    return stored


def preview_history_csv(csv_text, decisions=None):
    """Show what an update would change. Nothing is written."""
    records = history_records(csv_text)
    with _db_lock, _connect() as con:
        return plan(records, _stored_history(con), decisions)[0]


def import_history_csv(csv_text, *, imported_by=None, default_session=None, source="history_csv", connection=None,
                       decisions=None, origin=None):
    """Add confirmed evidence once.

    Without ``decisions`` any conflict stops the whole import. With them,
    unresolved conflicts keep the stored value and the rest is saved.
    """
    records = history_records(csv_text, default_session=default_session)
    if not records:
        raise ValueError("Choose a history CSV containing at least one relationship.")
    now = datetime.now(timezone.utc).isoformat()
    origin = origin or source
    ids = {}
    with _import_connection(connection) as con:
        if connection is None:
            con.execute("BEGIN IMMEDIATE")
        stored = _stored_history(con)
        outcomes, final = plan(records, stored, decisions)
        clash = next((o for o in outcomes if o["status"] == "conflict"), None)
        if clash and decisions is None:
            raise HistoryConflict(
                f"Review the count and origin for a stored relationship (stored {clash['stored']}, "
                f"supplied {clash['incoming']}). No changes saved. Preview the file to choose which to keep."
            )
        for label in dict.fromkeys(key[2] for key in [*records, *final]):
            existing = con.execute("SELECT id FROM sessions WHERE label=?", (label,)).fetchall()
            if len(existing) > 1:
                raise HistoryConflict("Duplicate stored session labels. Rename the sessions before importing.")
            if existing:
                ids[label] = existing[0]["id"]
            elif any(key[2] == label for key in final):
                ids[label] = con.execute(
                    "INSERT INTO sessions(label, imported_at, imported_by) VALUES(?,?,?)",
                    (label, now, imported_by),
                ).lastrowid
        for key, events in final.items():
            sid, iid, label = key
            old = stored.get(key)
            if not events:
                con.execute("DELETE FROM pairings WHERE id=?", (old["id"],))
                continue
            count, evidence = columns(events)
            reported = {e for e in events if e[0] == "reported"}
            # The origin and verification belong to the count, so an unchanged count keeps them.
            same = bool(old) and reported == {e for e in old["events"] if e[0] == "reported"}
            verified = (None, None) if not reported or origin != "staff" else (imported_by, now)
            if old is None:
                con.execute(
                    "INSERT INTO pairings(session_id, swimmer_id, instructor_id, num_sessions, source, evidence, "
                    "count_origin, verified_by, verified_at) VALUES(?,?,?,?,?,?,?,?,?)",
                    (ids[label], sid, iid, count, source, evidence, origin if reported else None, *verified),
                )
                continue
            con.execute("UPDATE pairings SET num_sessions=?, evidence=?, source=? WHERE id=?",
                        (count, evidence, source if old["source"] == "solver" else old["source"], old["id"]))
            if not same:
                con.execute("UPDATE pairings SET count_origin=?, verified_by=?, verified_at=? WHERE id=?",
                            (origin if reported else None, *verified, old["id"]))
            elif old["origin"] and reported:
                con.execute("UPDATE pairings SET count_origin=? WHERE id=?", (old["origin"], old["id"]))
    imported = sum(key in records for key in final)
    total = sum(1 for _ in csv.DictReader(io.StringIO(csv_text, newline="")))
    return {"imported": imported, "skipped": total - imported, "sessions": list(ids), "ids": list(ids.values()),
            "unresolved": sum(o["status"] == "conflict" for o in outcomes)}


def import_pairings_csv(csv_text: str, label: str, source: str = "jackrabbit_import",
                        imported_by: Optional[str] = None) -> int:
    """Compatibility import for a single label, preserving supplied counts."""
    records = history_records(csv_text, default_session=label)
    if any(session != label for _, _, session in records):
        raise ValueError("Use the multi-session history importer for different session labels.")
    return import_history_csv(csv_text, default_session=label, source=source, imported_by=imported_by)["ids"][0]


@contextmanager
def bundle_transaction(previous, candidate, save_settings):
    """Coordinate the atomic settings replace with the SQLite commit.

    The undo row survives a crash between replace and commit. A successful
    database commit removes it in the same transaction as the imported rows.
    """
    with _db_lock, _connect() as con:
        with con:
            con.execute("INSERT INTO bundle_recovery(id, target, previous) VALUES(1, ?, ?)",
                        (candidate["last_selected_files"]["classes"], json.dumps(previous)))
        replaced = False
        try:
            with con:
                con.execute("BEGIN IMMEDIATE")
                yield con
                con.execute("DELETE FROM bundle_recovery")
                save_settings(candidate)
                replaced = True
        except Exception:
            # save_settings uses atomic replacement. A failure before that
            # replacement leaves the previous file intact.
            if replaced:
                save_settings(previous)
            with con:
                con.execute("DELETE FROM bundle_recovery")
            raise


def recover_bundle(settings, save_settings):
    """Roll back an interrupted selection before publishing startup state."""
    with _db_lock, _connect() as con:
        row = con.execute("SELECT target, previous FROM bundle_recovery").fetchone()
        if row is None:
            return
        if settings["last_selected_files"].get("classes") == row["target"]:
            previous = json.loads(row["previous"])
            save_settings(previous)
            settings.clear()
            settings.update(previous)
        con.execute("DELETE FROM bundle_recovery")


@contextmanager
def _import_connection(connection):
    if connection is not None:
        yield connection
    else:
        with _db_lock, _connect() as con:
            yield con


def import_jackrabbit_pairings_csv(csv_text: str, imported_by: Optional[str] = None, *, connection=None) -> dict:
    """Preserve archived links grouped by relationship and registration term.

    The bundle transaction supplies its own connection. Direct callers can
    also upload counted history or the versioned event contract.
    """
    reader = csv.DictReader(io.StringIO(csv_text))
    fieldnames = set(reader.fieldnames or [])
    required = {"swimmer_id", "instructor_id", "session"}
    missing = required - fieldnames
    if missing:
        raise ValueError(f"CSV missing required columns: {sorted(missing)}")

    if "num_sessions" in fieldnames or "history_version" in fieldnames:
        # Older API clients may send counted CSVs to the Jackrabbit endpoint.
        if connection is not None:
            raise ValueError("Use the history CSV importer for counted rows.")
        return import_history_csv(csv_text, imported_by=imported_by)

    validate_csv_shape(io.StringIO(csv_text, newline=""), "Pairings")
    rows = list(enrollment_rows(csv_text))
    total = sum(1 for _ in reader)
    # Name unusable links by row. Nothing fills in a missing term or ID.
    invalid, problems = link_problems(numbered_rows(csv_text))
    problems += excluded_rows(csv_text)
    if not rows:
        return {"imported": 0, "skipped": total, "sessions": [], "invalid": invalid, "problems": problems}
    result = import_history_csv(history_csv(rows), imported_by=imported_by,
                                source="jackrabbit_import", connection=connection)
    result.pop("ids")
    result.update(skipped=total - result["imported"], invalid=invalid, problems=problems)
    return result


def list_sessions() -> list[dict]:
    """Return all sessions ordered newest-first."""
    with _connect() as con:
        rows = con.execute(
            "SELECT id, label, imported_at FROM sessions ORDER BY id DESC"
        ).fetchall()
    return [dict(r) for r in rows]


def list_sessions_with_counts(*, connection=None) -> list[dict]:
    """Return all sessions ordered newest-first, each with a pairing_count field."""
    with _import_connection(connection) as con:
        sessions = con.execute("SELECT id, label, imported_at FROM sessions ORDER BY id DESC").fetchall()
        versions = _term_evidence(con)
    result = []
    for row in sessions:
        item = dict(row)
        evidence = versions.get(item["id"], [])
        item["pairing_count"] = len(evidence)
        item["sources"] = sorted({pair["source"] for pair in evidence if pair["source"]})
        item["version"] = digest([item["label"], evidence])
        result.append(item)
    return result


def _term_evidence(con: sqlite3.Connection, session_id: int | None = None) -> dict[int, list[dict]]:
    """Include changed relationships even if the number of pairings stays the same."""
    query = "SELECT * FROM pairings"
    if session_id is not None:
        query += " WHERE session_id = ?"
    grouped: dict[int, list[dict]] = {}
    for row in con.execute(query + " ORDER BY id", () if session_id is None else (session_id,)):
        grouped.setdefault(row["session_id"], []).append(dict(row))
    return grouped


def rename_session(session_id: int, new_label: str, expected: Optional[str] = None) -> Optional[dict]:
    """Rename a session. Returns the updated row, or None if it doesn't exist.

    Raises ValueError when the label is empty or already used by another
    session (labels are the dedupe key for solver saves and imports).
    """
    label = (new_label or "").strip()
    if not label:
        raise ValueError("Session label cannot be empty")

    with _db_lock, _connect() as con:
        row = con.execute(
            "SELECT id FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
        if row is None:
            return None
        if expected is not None:
            require_current(expected, _term_version(con, session_id))
        clash = con.execute(
            "SELECT id FROM sessions WHERE label = ? AND id != ?", (label, session_id)
        ).fetchone()
        if clash:
            raise ValueError(f"Another session is already named '{label}'")
        con.execute("UPDATE sessions SET label = ? WHERE id = ?", (label, session_id))
        con.commit()
        updated = con.execute(
            "SELECT id, label, imported_at FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
    return dict(updated)


def _term_version(con: sqlite3.Connection, session_id: int) -> str:
    """Identify one term and its relationships as listed to the operator."""
    return digest([
        con.execute("SELECT label FROM sessions WHERE id = ?", (session_id,)).fetchone()[0],
        _term_evidence(con, session_id).get(session_id, []),
    ])


def delete_session(session_id: int, expected: Optional[str] = None) -> bool:
    """Delete a session and all of its pairings. Returns False if not found."""
    with _db_lock, _connect() as con:
        row = con.execute(
            "SELECT id FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
        if row is None:
            return False
        if expected is not None:
            require_current(expected, _term_version(con, session_id))
        con.execute("DELETE FROM pairings WHERE session_id = ?", (session_id,))
        con.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        con.commit()
    return True


# ---------------------------------------------------------------------------
# Instructor CRUD
# ---------------------------------------------------------------------------


def _instructor_row_to_dict(row: sqlite3.Row) -> dict:
    d = dict(row)
    # Migrations cleared unconfirmed permissions, so a known one marks a staff edit.
    if d.get("profile_source") == 1 and any(d.get(f) in (0, 1) for f in _QUALIFICATIONS):
        d["profile_source"] = 2
    # Expose a convenience flag for the frontend
    d["needs_update"] = bool(d.get("profile_source", 1) != 0)
    return d


# Fields compared/written by the CSV import (derived fields are recomputed)
_IMPORT_NAME_FIELDS = ("first_name", "last_name")
_QUALIFICATIONS = ("can_teach_babies", "can_teach_adults", "can_teach_adapted")
_IMPORT_BOOL_FIELDS = ("is_team_captain", *_QUALIFICATIONS)
_IMPORT_FIELDS = _IMPORT_NAME_FIELDS + _PROFILE_FIELDS + _IMPORT_BOOL_FIELDS

# Human-friendly CSV headers accepted for the profile id columns
_PROFILE_FIELD_ALIASES = {
    "primary_color_id":   ("primary_color_id", "primary_color"),
    "secondary_color_id": ("secondary_color_id", "secondary_color"),
    "primary_style_id":   ("primary_style_id", "primary_style"),
    "secondary_style_id": ("secondary_style_id", "secondary_style"),
}

_CAPABILITY_TRUE_VALUES = {"1", "true", "t", "yes", "y", "x"}
_CAPABILITY_FALSE_VALUES = {"0", "false", "f", "no", "n"}


def _parse_capability(
    value: Any, field: str, row_num: int, warnings: list[str], *, blank: Optional[int]
) -> Optional[int]:
    """Parse X, T/F, True/False, Yes/No or 1/0 into 1/0, and unknown into None."""
    v = str(value or "").strip().lower()
    if not v:
        return blank
    if v in _CAPABILITY_TRUE_VALUES:
        return 1
    if v in _CAPABILITY_FALSE_VALUES:
        return 0
    if v != "?":
        warnings.append(f"Row {row_num}: unrecognized {field} value {str(value).strip()!r} — review required")
    return None


def _resolve_reference_value(
    raw: Any,
    lookup: Optional[dict],
    field: str,
    row_num: int,
    warnings: list[str],
    *,
    from_id_column: bool,
) -> Optional[str]:
    """Resolve an exact ID or a human CSV name, warning about fuzzy matches."""
    v = str(raw or "").strip()
    if not v:
        return None
    lookup = lookup or {}
    key = " ".join(v.split()).lower()
    name_match = lookup.get(v.lower()) or lookup.get(key)
    if name_match and not from_id_column:
        return str(name_match[0])
    if v.isascii() and v.lstrip("+-").isdigit():
        return v
    if lookup and any(str(ref_id) == v for ref_id, _ in lookup.values()):
        return v
    if not lookup and from_id_column:
        return v
    label = field.removesuffix("_id")  # match the human CSV header, e.g. primary_color
    if not lookup:
        warnings.append(f"Row {row_num}: {label} {v!r} could not be resolved (no reference data loaded) — left empty")
        return None
    if name_match:
        return str(name_match[0])
    close = difflib.get_close_matches(key, lookup.keys(), n=1, cutoff=0.7)
    if close:
        ref_id, canonical = lookup[close[0]]
        warnings.append(f"Row {row_num}: {label} {v!r} interpreted as '{canonical}' — please confirm")
        return str(ref_id)
    known = ", ".join(sorted(canonical for _, canonical in lookup.values()))
    warnings.append(f"Row {row_num}: {label} {v!r} is not a known name (known: {known}) — left empty")
    return None


def _derived_profile_fields(row: dict) -> tuple[int, int]:
    """Return (used_default_profile, profile_source). Zeroes mean complete, 2 partly completed."""
    if not any(row.get(f) in (0, 1) for f in _QUALIFICATIONS) and not any(
            str(row.get(f) or "").strip() for f in _PROFILE_FIELDS):
        return 1, 1
    if any(row.get(f) not in (0, 1) for f in _QUALIFICATIONS):
        return 1, 2
    if not all(str(row.get(f) or "").strip() for f in _IMPORT_NAME_FIELDS):
        return 1, 2
    if not all(str(row.get(f) or "").strip() for f in _PROFILE_FIELDS):
        return 1, 2
    return 0, 0


def parse_instructors_csv_text(
    csv_text: str,
    color_lookup: Optional[dict] = None,
    style_lookup: Optional[dict] = None,
    *,
    strict_ids: bool = False,
) -> tuple[list[dict], list[str]]:
    """
    Parse instructors CSV text into normalized row dicts.
    Returns (rows, warnings). Raises ValueError on missing required columns.
    Preview warns on ambiguous IDs. Writes reject them before changing the database.

    Accepts both machine and human-friendly formats:
    - capability columns: 1/0, True/False, T/F, Yes/No, X/blank, or ? for unknown
    - color/style columns: numeric ids or names (headers primary_color_id or
      primary_color, etc.); lookups map lowercase name → (id, canonical_name)
    """
    reader = csv.DictReader(io.StringIO(csv_text.lstrip('﻿')))
    required = {"instructor_id"}
    headers = reader.fieldnames or []
    if len(headers) != len(set(headers)):
        raise ValueError("Duplicate instructor CSV columns")
    human_format = all(f.removesuffix("_id") in headers and f not in headers for f in _PROFILE_FIELDS)
    missing = required - set(headers)
    if missing:
        raise ValueError(f"Instructor CSV is missing columns: {sorted(missing)}")

    lookups = {
        "primary_color_id": color_lookup, "secondary_color_id": color_lookup,
        "primary_style_id": style_lookup, "secondary_style_id": style_lookup,
    }

    warnings: list[str] = []
    by_id: dict[str, dict] = {}
    for row_num, r in enumerate(reader, start=2):
        iid = str(r.get("instructor_id") or "").strip()
        if None in r or None in r.values():
            raise ValueError(f"Row {row_num}: wrong number of instructor fields")
        if strict_ids and (not iid or iid in by_id):
            raise ValueError(f"Row {row_num}: missing or duplicate instructor_id")
        if not iid:
            warnings.append(f"Row {row_num}: skipped — missing instructor_id")
            continue
        if iid in by_id:
            warnings.append(f"Row {row_num}: duplicate instructor_id {iid} — later row replaces earlier one")

        row: dict[str, Any] = {"instructor_id": iid}
        for f in _IMPORT_NAME_FIELDS:
            row[f] = str(r.get(f) or "").strip()
        for f in _PROFILE_FIELDS:
            column = next((alias for alias in _PROFILE_FIELD_ALIASES[f] if alias in r), f)
            row[f] = _resolve_reference_value(
                r.get(column), lookups[f], f, row_num, warnings, from_id_column=column == f,
            )
        # A blank machine value says nothing about a saved captain.
        row["is_team_captain"] = _parse_capability(
            r.get("is_team_captain"), "is_team_captain", row_num, warnings,
            blank=0 if human_format and "is_team_captain" in r else None,
        )
        for f in _QUALIFICATIONS:
            # Human X/blank exports explicitly use a blank for No. In machine
            # inputs an absent or blank qualification is unknown.
            row[f] = _parse_capability(
                r.get(f), f, row_num, warnings, blank=0 if human_format and f in r else None
            )
        if is_placeholder(r):
            row.update(dict.fromkeys(_PROFILE_FIELDS + _QUALIFICATIONS), is_team_captain=None)
        row["used_default_profile"], row["profile_source"] = _derived_profile_fields(row)
        if row["profile_source"]:
            warnings.append(f"Row {row_num}: complete the instructor profile and teaching qualifications")
        by_id[iid] = row

    return list(by_id.values()), warnings


def preview_instructors_import(
    csv_text: str,
    color_lookup: Optional[dict] = None,
    style_lookup: Optional[dict] = None,
) -> dict:
    """
    Compare an instructors CSV against the current DB without writing anything.
    Returns a diff payload:
      new        — rows whose instructor_id is not in the DB
      changed    — rows that differ, with field-level old/new values
      unchanged  — count of identical rows
      missing_from_csv — instructors in the DB but absent from the CSV (never deleted)
      warnings   — parse warnings (skipped/duplicate rows, name interpretations)
    """
    rows, warnings = parse_instructors_csv_text(csv_text, color_lookup, style_lookup)
    with _connect() as con:
        version = _profiles_version(con)
        existing = {i["instructor_id"]: i for i in _all_instructors(con)}

    new_rows: list[dict] = []
    changed: list[dict] = []
    unchanged = 0
    seen_ids: set[str] = set()

    for row in rows:
        seen_ids.add(row["instructor_id"])
        current = existing.get(row["instructor_id"])
        if current is None:
            new_rows.append(dict(row, is_team_captain=row["is_team_captain"] or 0))
            continue
        # An identity refresh must not propose clearing curated fields.
        if row["profile_source"] == 1:
            unchanged += 1
            continue
        changes = []
        for f in _IMPORT_FIELDS:
            old_val = current.get(f)
            new_val = row.get(f)
            if f in _IMPORT_NAME_FIELDS:
                old_val = str(old_val or "").strip()
            elif f == "is_team_captain":
                old_val = 1 if old_val else 0
            # A blank never clears a saved value.
            if new_val not in (None, "") and old_val != new_val:
                changes.append({"field": f, "old": old_val, "new": new_val})
        if changes:
            changed.append(
                {
                    "instructor_id": row["instructor_id"],
                    "name": " ".join(p for p in (row["first_name"], row["last_name"]) if p),
                    "current_name": " ".join(
                        p for p in (str(current.get("first_name") or "").strip(),
                                    str(current.get("last_name") or "").strip()) if p
                    ),
                    "changes": changes,
                }
            )
        else:
            unchanged += 1

    missing_from_csv = [
        {
            "instructor_id": iid,
            "name": " ".join(
                p for p in (str(inst.get("first_name") or "").strip(),
                            str(inst.get("last_name") or "").strip()) if p
            ),
        }
        for iid, inst in existing.items()
        if iid not in seen_ids
    ]

    return {
        "new": new_rows,
        "changed": changed,
        "unchanged": unchanged,
        "missing_from_csv": missing_from_csv,
        "total_rows": len(rows),
        "warnings": warnings,
        "version": version,
    }


def apply_instructors_import(
    csv_text: str,
    accepted: list,
    color_lookup: Optional[dict] = None,
    style_lookup: Optional[dict] = None,
    imported_by: Optional[str] = None,
    *, connection=None, retired: dict[str, set[str]] | None = None, expected: Optional[str] = None,
) -> dict:
    """
    Upsert only the accepted instructor rows from the CSV into the DB.

    Each entry in `accepted` is either:
      - a plain instructor_id string — take the full CSV row, or
      - {"instructor_id": "...", "fields": ["last_name", ...]} — for existing
        instructors, take only those fields from the CSV and keep the rest of
        the DB row as-is. An empty/unknown field list means nothing to apply.

    Identity-only and defaulted rows never replace a saved profile. A CSV
    cannot mark a profile complete without all required values.

    Before writing, the previous state of every affected row is snapshotted
    into instructor_import_history so the import can be undone. ``expected``
    is the version returned by the preview and stops an outdated apply.
    Returns {"created": n, "updated": n, "history_id": id}.
    """
    rows, _ = parse_instructors_csv_text(csv_text, color_lookup, style_lookup, strict_ids=True)
    return _apply_instructor_rows(
        rows, accepted, imported_by, connection=connection, retired=retired, expected=expected)


def _write_imported_instructor(con: sqlite3.Connection, values: dict) -> None:
    con.execute(
        """
        INSERT INTO instructors (
            instructor_id, first_name, last_name,
            primary_color_id, secondary_color_id,
            primary_style_id, secondary_style_id,
            is_team_captain, can_teach_babies, can_teach_adults, can_teach_adapted,
            used_default_profile, profile_source, updated_at, updated_by
        ) VALUES (
            :instructor_id, :first_name, :last_name,
            :primary_color_id, :secondary_color_id, :primary_style_id, :secondary_style_id,
            :is_team_captain, :can_teach_babies, :can_teach_adults, :can_teach_adapted,
            :used_default_profile, :profile_source, :updated_at, :updated_by
        )
        ON CONFLICT(instructor_id) DO UPDATE SET
            first_name           = excluded.first_name,
            last_name            = excluded.last_name,
            primary_color_id     = excluded.primary_color_id,
            secondary_color_id   = excluded.secondary_color_id,
            primary_style_id     = excluded.primary_style_id,
            secondary_style_id   = excluded.secondary_style_id,
            is_team_captain      = excluded.is_team_captain,
            can_teach_babies     = excluded.can_teach_babies,
            can_teach_adults     = excluded.can_teach_adults,
            can_teach_adapted    = excluded.can_teach_adapted,
            used_default_profile = excluded.used_default_profile,
            profile_source       = excluded.profile_source,
            updated_at           = excluded.updated_at,
            updated_by           = excluded.updated_by
        """,
        values,
    )


def save_profile_fields(
    updates: dict[str, dict[str, str]], *, retired: dict[str, set[str]] | None = None,
) -> dict:
    """Write only the given fields of saved profiles, as one import that can be undone."""
    rows = [
        {**dict.fromkeys(_IMPORT_FIELDS), "instructor_id": iid, "profile_source": 2,
         **{f: int(v) if f in _QUALIFICATIONS else v for f, v in fields.items()}}
        for iid, fields in updates.items() if get_instructor(iid) is not None
    ]
    accepted = [{"instructor_id": iid, "fields": list(fields)} for iid, fields in updates.items()]
    return _apply_instructor_rows(rows, accepted, None, retired=retired)


def _apply_instructor_rows(
    rows: list[dict], accepted: list, imported_by: Optional[str],
    *, connection=None, retired: dict[str, set[str]] | None = None, expected: Optional[str] = None,
) -> dict:
    rows_by_id = {r["instructor_id"]: r for r in rows}

    requested: dict[str, Optional[list[str]]] = {}
    for entry in accepted:
        if isinstance(entry, dict):
            iid = str(entry.get("instructor_id", "")).strip()
            fields = entry.get("fields")
            fields = [f for f in fields if f in _IMPORT_FIELDS] if isinstance(fields, list) else None
        else:
            iid = str(entry).strip()
            fields = None
        if iid:
            requested[iid] = fields

    now = datetime.now(timezone.utc).isoformat()
    created = updated = 0
    created_ids: list[str] = []
    previous_rows: list[dict] = []

    with _import_connection(connection) as con:
        if expected is not None:
            require_current(expected, _profiles_version(con))
        existing_ids = {
            r["instructor_id"] for r in con.execute("SELECT instructor_id FROM instructors").fetchall()
        }
        for iid, fields in requested.items():
            row = rows_by_id.get(iid)
            if row is None:
                continue
            if fields is not None and not fields:
                continue  # explicit empty selection — nothing to apply
            if iid in existing_ids:
                if row["profile_source"] == 1:
                    continue
                before = dict(con.execute(
                    "SELECT * FROM instructors WHERE instructor_id = ?", (iid,)
                ).fetchone())
                previous_rows.append(before)
                row = {**before, **{f: row[f] for f in (_IMPORT_FIELDS if fields is None else fields)
                                    if row[f] not in (None, "")}}
                row["used_default_profile"], row["profile_source"] = _derived_profile_fields(row)
            else:
                before = {}
                created_ids.append(iid)
            validate_trait_changes(before, row, retired)
            _write_imported_instructor(con, {**row, "is_team_captain": row["is_team_captain"] or 0,
                                             "updated_at": now, "updated_by": imported_by})
            if row["instructor_id"] in existing_ids:
                updated += 1
            else:
                created += 1

        history_id = None
        if created or updated:
            summary = f"{created} added, {updated} updated"
            snapshot = json.dumps({"created_ids": created_ids, "previous_rows": previous_rows})
            cur = con.execute(
                "INSERT INTO instructor_import_history (imported_at, summary, snapshot, imported_by) "
                "VALUES (?,?,?,?)",
                (now, summary, snapshot, imported_by),
            )
            history_id = cur.lastrowid
            # keep only the most recent imports
            con.execute(
                "DELETE FROM instructor_import_history WHERE id NOT IN "
                "(SELECT id FROM instructor_import_history ORDER BY id DESC LIMIT 10)"
            )

    return {"created": created, "updated": updated, "history_id": history_id}


def last_instructor_import() -> Optional[dict]:
    """Return {id, imported_at, summary, imported_by} for the most recent undoable import, or None."""
    with _connect() as con:
        row = con.execute(
            "SELECT id, imported_at, summary, imported_by FROM instructor_import_history "
            "ORDER BY id DESC LIMIT 1"
        ).fetchone()
    return dict(row) if row else None


def undo_instructors_import(history_id: Optional[int] = None) -> dict:
    """
    Revert an instructor import: rows it created are deleted, rows it changed
    are restored to their snapshotted state. Defaults to the most recent
    import. The history entry is consumed (an undo cannot itself be undone).
    Returns {"restored": n, "removed": n, "summary": str}.
    """
    with _db_lock, _connect() as con:
        if history_id is None:
            row = con.execute(
                "SELECT * FROM instructor_import_history ORDER BY id DESC LIMIT 1"
            ).fetchone()
        else:
            row = con.execute(
                "SELECT * FROM instructor_import_history WHERE id = ?", (int(history_id),)
            ).fetchone()
        if row is None:
            raise ValueError("No import to undo")

        snapshot = json.loads(row["snapshot"])
        created_ids = snapshot.get("created_ids", [])
        previous_rows = snapshot.get("previous_rows", [])

        removed = 0
        for iid in created_ids:
            cur = con.execute("DELETE FROM instructors WHERE instructor_id = ?", (str(iid),))
            removed += cur.rowcount
        for prev in previous_rows:
            # Earlier import snapshots can omit fields added to later profiles.
            _write_imported_instructor(con, {
                "first_name": "",
                "last_name": "",
                "primary_color_id": None,
                "secondary_color_id": None,
                "primary_style_id": None,
                "secondary_style_id": None,
                "is_team_captain": 0,
                "can_teach_babies": None,
                "can_teach_adults": None,
                "can_teach_adapted": None,
                "used_default_profile": 1,
                "profile_source": 1,
                "updated_at": None,
                "updated_by": None,
                **prev,
                "instructor_id": prev["instructor_id"],
            })
        con.execute("DELETE FROM instructor_import_history WHERE id = ?", (row["id"],))
        con.commit()

    return {"restored": len(previous_rows), "removed": removed, "summary": row["summary"]}


def import_instructors_csv(csv_path: Path, *, retired: dict[str, set[str]] | None = None) -> int:
    """Apply the same completion and identity rules as a reviewed upload."""
    rows, _ = parse_instructors_csv_text(csv_path.read_text(encoding="utf-8-sig"), strict_ids=True)
    result = _apply_instructor_rows(rows, [row["instructor_id"] for row in rows], None, retired=retired)
    return result["created"] + result["updated"]


def _all_instructors(con: sqlite3.Connection) -> list[dict]:
    rows = con.execute("SELECT * FROM instructors ORDER BY last_name, first_name").fetchall()
    return [_instructor_row_to_dict(row) for row in rows]


def _profiles_version(con: sqlite3.Connection) -> str:
    """Identify every saved profile, so a reviewed import applies only to what was compared."""
    return digest([list(row) for row in con.execute("SELECT * FROM instructors ORDER BY instructor_id")])


def list_instructors(needs_update_only: bool = False) -> list[dict]:
    """Return all instructors, optionally filtered to those needing a profile update."""
    with _connect() as con:
        if needs_update_only:
            rows = con.execute(
                "SELECT * FROM instructors WHERE profile_source != 0 ORDER BY last_name, first_name"
            ).fetchall()
        else:
            return _all_instructors(con)
    return [_instructor_row_to_dict(r) for r in rows]


def get_instructor(instructor_id: str) -> Optional[dict]:
    """Return a single instructor dict or None if not found."""
    with _connect() as con:
        row = con.execute(
            "SELECT * FROM instructors WHERE instructor_id = ?", (str(instructor_id),)
        ).fetchone()
    return _instructor_row_to_dict(row) if row else None


def update_instructor(
    instructor_id: str,
    fields: dict[str, Any],
    updated_by: Optional[str] = None,
    *, retired: dict[str, set[str]] | None = None,
    **expected: Optional[str],
) -> Optional[dict]:
    """
    Update editable fields on an instructor row.
    Automatically recalculates used_default_profile and profile_source from
    the merged traits and qualifications. A qualification of None is not set.
    updated_by records who made the change (None when no operator name was
    provided). When ``expected`` is supplied, raise StaleEdit unless it is the
    stored updated_at value.
    Returns the updated instructor dict, or None if not found.
    """
    # Filter to allowed fields only
    allowed = {k: v for k, v in fields.items() if k in _INSTRUCTOR_EDITABLE}
    if not allowed:
        return get_instructor(instructor_id)

    now = datetime.now(timezone.utc).isoformat()

    with _db_lock, _connect() as con:
        # Check exists
        existing = con.execute(
            "SELECT * FROM instructors WHERE instructor_id = ?", (str(instructor_id),)
        ).fetchone()
        if existing is None:
            return None
        if "expected" in expected and existing["updated_at"] != expected["expected"]:
            raise StaleEdit

        for field in _QUALIFICATIONS:
            if field in allowed and allowed[field] not in (0, 1):
                allowed[field] = None
        for field in _PROFILE_FIELDS:
            if field in allowed and allowed[field] is not None:
                allowed[field] = str(allowed[field]).strip()
        validate_trait_changes(dict(existing), allowed, retired)
        used_default, profile_source = _derived_profile_fields({**dict(existing), **allowed})

        # Apply update
        set_clause = ", ".join(f"{k} = ?" for k in allowed)
        values = list(allowed.values())
        con.execute(
            f"UPDATE instructors SET {set_clause}, "
            f"used_default_profile = ?, profile_source = ?, updated_at = ?, updated_by = ? "
            f"WHERE instructor_id = ?",
            values + [used_default, profile_source, now, updated_by, str(instructor_id)],
        )
        con.commit()

    return get_instructor(instructor_id)


def export_instructors_solver_csv() -> str:
    """
    Return instructors as CSV in the solver's expected format (includes the
    can_teach_NL column, which the DB does not track and cannot certify).
    """
    headers = [
        "instructor_id", "first_name", "last_name",
        "primary_color_id", "secondary_color_id", "primary_style_id", "secondary_style_id",
        "is_team_captain", "can_teach_NL", "can_teach_babies", "can_teach_adults", "can_teach_adapted",
        "used_default_profile", "profile_source",
    ]
    rows = list_instructors()
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=headers, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    for r in rows:
        writer.writerow({**r, "can_teach_NL": 0})
    return out.getvalue()


def count_instructors() -> int:
    """Return the number of instructors in the DB."""
    with _connect() as con:
        row = con.execute("SELECT COUNT(*) AS n FROM instructors").fetchone()
    return int(row["n"])


def instructor_stats() -> dict:
    """Aggregate staffing counts for the staffing overview.

    Returns totals, profile completeness, capability counts, and per-id
    color/style distributions (primary and secondary counted separately;
    id None means the field is unset).
    """
    def _distribution(con: sqlite3.Connection, primary_col: str, secondary_col: str) -> list[dict]:
        counts: dict[Optional[str], dict] = {}
        for col, key in ((primary_col, "primary"), (secondary_col, "secondary")):
            for row in con.execute(
                f"SELECT {col} AS id, COUNT(*) AS n FROM instructors GROUP BY {col}"
            ):
                entry = counts.setdefault(row["id"], {"id": row["id"], "primary": 0, "secondary": 0})
                entry[key] = row["n"]
        # Unset ids last, otherwise by id for a stable order
        return sorted(counts.values(), key=lambda e: (e["id"] is None, e["id"] or ""))

    with _connect() as con:
        totals = con.execute(
            "SELECT COUNT(*) AS total, "
            "COALESCE(SUM(CASE WHEN profile_source = 0 THEN 1 ELSE 0 END), 0) AS complete, "
            "COALESCE(SUM(can_teach_babies), 0)  AS babies, "
            "COALESCE(SUM(can_teach_adults), 0)  AS adults, "
            "COALESCE(SUM(can_teach_adapted), 0) AS adapted, "
            "COALESCE(SUM(is_team_captain), 0)   AS captains "
            "FROM instructors"
        ).fetchone()
        colors = _distribution(con, "primary_color_id", "secondary_color_id")
        styles = _distribution(con, "primary_style_id", "secondary_style_id")

    return {
        "total": totals["total"],
        "complete": totals["complete"],
        "capabilities": {
            "can_teach_babies":  totals["babies"],
            "can_teach_adults":  totals["adults"],
            "can_teach_adapted": totals["adapted"],
            "is_team_captain":   totals["captains"],
        },
        "colors": colors,
        "styles": styles,
    }


def export_instructors_csv(
    needs_update_only: bool = False,
    name_query: str = "",
    color_names: Optional[dict] = None,
    style_names: Optional[dict] = None,
) -> str:
    """
    Return a human-friendly CSV of instructors for editing in a spreadsheet:
    - capability columns use 'X' (can teach) / blank (can't) / '?' (not set)
    - color/style columns contain names when id→name maps are provided
      (falling back to the raw id), under primary_color/primary_style headers
    - derived columns (used_default_profile) are omitted

    Optional filters mirror the Manage Instructors view: needs_update_only
    keeps incomplete profiles, name_query is a case-insensitive substring
    match on "first last". The import parser accepts everything this emits.
    """
    headers = [
        "instructor_id", "first_name", "last_name",
        "primary_color", "secondary_color", "primary_style", "secondary_style",
        "is_team_captain", "can_teach_babies", "can_teach_adults", "can_teach_adapted",
    ]
    rows = list_instructors(needs_update_only=needs_update_only)
    q = str(name_query or "").strip().lower()
    if q:
        rows = [r for r in rows if q in f"{r.get('first_name', '')} {r.get('last_name', '')}".lower()]

    def ref_name(value, names):
        if value in (None, ""):
            return ""
        if names:
            return names.get(str(value), str(value))
        return str(value)

    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=headers, lineterminator="\n")
    writer.writeheader()
    for r in rows:
        writer.writerow({
            "instructor_id": r["instructor_id"],
            "first_name": r.get("first_name", ""),
            "last_name": r.get("last_name", ""),
            "primary_color": ref_name(r.get("primary_color_id"), color_names),
            "secondary_color": ref_name(r.get("secondary_color_id"), color_names),
            "primary_style": ref_name(r.get("primary_style_id"), style_names),
            "secondary_style": ref_name(r.get("secondary_style_id"), style_names),
            "is_team_captain": "X" if r.get("is_team_captain") else "",
            # A value staff never supplied is not an explicit No.
            **{field: {1: "X", 0: ""}.get(r[field], "?") for field in _QUALIFICATIONS},
        })
    return out.getvalue()
