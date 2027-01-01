"""Instructors that staff blocked for a swimmer, kept in local SQLite until staff remove them.

Only the two IDs and a date are stored. The reason and any note text never reach this store.
"""

from datetime import datetime, timezone

from backend import db

FIELD = "blocked_instructors"


def read(value) -> list[str]:
    """Return the distinct instructor IDs in one space-separated cell."""
    ids = sorted(set((value or "").split()))
    if not all(iid.isascii() and iid.isdigit() for iid in ids):
        raise ValueError("Use numeric instructor IDs for a block.")
    return ids


def active() -> dict[str, list[str]]:
    with db._connect() as con:
        found: dict[str, list[str]] = {}
        for sid, iid in con.execute("SELECT swimmer_id, instructor_id FROM instructor_blocks ORDER BY 1, 2"):
            found.setdefault(sid, []).append(iid)
        return found


def replace(changes: dict[str, list[str]]) -> None:
    """Set the complete list for each named swimmer. All changes commit together or none do."""
    now = datetime.now(timezone.utc).isoformat()
    with db._db_lock, db._connect() as con:
        for sid, ids in changes.items():
            stored = {iid for iid, in con.execute(
                "SELECT instructor_id FROM instructor_blocks WHERE swimmer_id = ?", (sid,))}
            con.executemany("DELETE FROM instructor_blocks WHERE swimmer_id = ? AND instructor_id = ?",
                            [(sid, iid) for iid in stored - set(ids)])
            con.executemany("INSERT INTO instructor_blocks VALUES (?, ?, ?)",
                            [(sid, iid, now) for iid in sorted(set(ids) - stored)])


def apply_saved(students, saved) -> None:
    """Write the saved blocks beside each swimmer. They replace whatever the file says."""
    for student in students:
        student[FIELD] = " ".join(saved.get((student.get("swimmer_id") or "").strip(), ()))


def of_slot(students) -> dict[str, list[str]]:
    return {s["swimmer_id"]: ids for s in students if (ids := read(s.get(FIELD)))}


def differs(slot, saved) -> bool:
    """A finalized slot keeps the blocks it was confirmed with."""
    if "membership" not in slot or slot.get("finalized"):
        return False
    booked = {sid for ids in slot["membership"].values() for sid in ids}
    return slot.get("blocks", {}) != {sid: saved[sid] for sid in booked if sid in saved}
