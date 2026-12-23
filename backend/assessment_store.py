"""Confirmed swimmer assessments in local SQLite, one version per change.

Only the Student ID, the type and dates are stored. Names, birth dates and
unconfirmed candidate links never reach this store.
"""

from datetime import datetime, timezone

from backend import db
from backend.edit_versions import StaleEdit

ORIGINS = ("import", "manual", "linked", "restored")
_FIELDS = "assessment_id, swimmer_id, swimmer_type_id, assessment_date, updated_at, updated_by, origin, active"


def _rows(con, where="", values=()):
    return [dict(row) for row in con.execute(
        f"SELECT {_FIELDS} FROM swimmer_assessments {where} ORDER BY swimmer_id, assessment_id DESC", values)]


def active() -> dict[str, dict]:
    """Return the assessment in use for each swimmer. Age never removes one."""
    with db._connect() as con:
        return {row["swimmer_id"]: row for row in _rows(con, "WHERE active = 1")}


def latest() -> dict[str, dict]:
    """Return the newest version for each swimmer, including deactivated ones."""
    with db._connect() as con:
        result: dict[str, dict] = {}
        for row in _rows(con):
            current = result.get(row["swimmer_id"])
            if current is None or row["active"] > current["active"]:
                result[row["swimmer_id"]] = row
        return result


def versions(swimmer_id: str) -> list[dict]:
    with db._connect() as con:
        return _rows(con, "WHERE swimmer_id = ?", (swimmer_id,))


def save(entries: list[dict], *, updated_by=None, expected: dict[str, int | None] | None = None) -> int:
    """Append one active version per entry. All entries commit together or none do."""
    now = datetime.now(timezone.utc).isoformat()
    with db._db_lock, db._connect() as con:
        for entry in entries:
            sid = entry["swimmer_id"]
            if expected is not None:
                row = con.execute("SELECT max(assessment_id * active), max(assessment_id) FROM swimmer_assessments "
                                  "WHERE swimmer_id = ?", (sid,)).fetchone()
                if (row[0] or row[1]) != expected.get(sid):
                    raise StaleEdit("Saved assessments changed. Preview the file again.")
            con.execute("UPDATE swimmer_assessments SET active = 0 WHERE swimmer_id = ?", (sid,))
            con.execute(
                "INSERT INTO swimmer_assessments (swimmer_id, swimmer_type_id, assessment_date, updated_at, "
                "updated_by, origin, active) VALUES (?, ?, ?, ?, ?, ?, 1)",
                (sid, entry["swimmer_type_id"], entry["assessment_date"] or None, now, updated_by, entry["origin"]))
    return len(entries)


def restore(swimmer_id: str, assessment_id: int, *, updated_by=None, expected: dict[str, int | None] | None = None) -> bool:
    """Reuse an earlier version as a new one, so the history stays complete."""
    chosen = next((row for row in versions(swimmer_id) if row["assessment_id"] == assessment_id), None)
    if chosen is None:
        return False
    save([dict(chosen, origin="restored")], updated_by=updated_by, expected=expected)
    return True


def deactivate(swimmer_id: str, expected: int | None = None) -> bool:
    """Match as Unknown and keep every version for restoring."""
    with db._db_lock, db._connect() as con:
        active = con.execute("SELECT assessment_id FROM swimmer_assessments WHERE swimmer_id = ? AND active = 1",
                             (swimmer_id,)).fetchone()
        if active and expected is not None and active[0] != expected:
            raise StaleEdit
        return con.execute("UPDATE swimmer_assessments SET active = 0 WHERE swimmer_id = ? AND active = 1",
                           (swimmer_id,)).rowcount > 0


def delete(swimmer_id: str) -> int:
    """Permanently remove every version of one swimmer from this database."""
    with db._db_lock, db._connect() as con:
        con.execute("PRAGMA secure_delete = ON")
        return con.execute("DELETE FROM swimmer_assessments WHERE swimmer_id = ?", (swimmer_id,)).rowcount
