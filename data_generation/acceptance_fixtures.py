"""Build a new, synthetic, single-slot acceptance dataset without any demo inputs."""

import argparse
from contextlib import closing
import csv
from pathlib import Path
import random
import sqlite3
import tempfile

from backend import db
from backend.jackrabbit_bundle import FILE_HEADERS, STUDENTS_FILE


UNASSIGNED_CASES = ("qualification_failure", "request_exclusion", "competing_assignment")


def _write(path, rows):
    with path.open("x", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _swimmer(sid, cid, age, level, needs=0, details="", notes="", survey=1):
    # Short, unique display names let us check the name-only PDF tables.
    return dict(
        swimmer_id=sid,
        first_name=f"S{sid}",
        last_name=f"C{cid}",
        swimmer_type_id=survey,
        skill_level=level,
        age=age,
        has_special_needs=needs,
        special_needs_details=details,
        notes=notes,
        pair_id="",
    )


def _coach(iid, *, babies=0, adults=0, adapted=0):
    return dict(
        instructor_id=iid,
        first_name="Coach",
        last_name=f"I{iid}",
        primary_color_id=1,
        secondary_color_id=2,
        primary_style_id=1,
        secondary_style_id=2,
        is_team_captain=0,
        can_teach_NL=1,
        can_teach_babies=babies,
        can_teach_adults=adults,
        can_teach_adapted=adapted,
        used_default_profile=0,
        profile_source=0,
    )


def _database(path, profiles, history):
    # Use the application's migrations but leave the process-wide selection alone.
    previous = db._db_path
    try:
        db.init_db(path)
    finally:
        db._db_path = previous

    # Fixed timestamps make this fixture reproducible. The current schema stores
    # one relationship per session, so represent counts with distinct sessions.
    with closing(sqlite3.connect(path)) as con, con:
        con.execute("PRAGMA foreign_keys = ON")
        con.executemany(
            """INSERT INTO instructors (
                instructor_id, first_name, last_name, primary_color_id, secondary_color_id,
                primary_style_id, secondary_style_id, is_team_captain, can_teach_babies,
                can_teach_adults, can_teach_adapted, used_default_profile, profile_source
            ) VALUES (
                :instructor_id, :first_name, :last_name, :primary_color_id, :secondary_color_id,
                :primary_style_id, :secondary_style_id, :is_team_captain, :can_teach_babies,
                :can_teach_adults, :can_teach_adapted, :used_default_profile, :profile_source
            )""",
            profiles,
        )
        for number in range(1, 1 + max(row["num_sessions"] for row in history)):
            con.execute(
                "INSERT INTO sessions (id, label, imported_at) VALUES (?, ?, ?)",
                (number, f"Synthetic {number}", f"2000-01-0{number}T00:00:00+00:00"),
            )
            con.executemany(
                """INSERT INTO pairings (session_id, swimmer_id, instructor_id, source, num_sessions)
                   VALUES (?, ?, ?, 'synthetic', 1)""",
                [
                    (number, r["swimmer_id"], r["instructor_id"])
                    for r in history
                    if r["num_sessions"] >= number
                ],
            )


def _raw_variants(root, swimmers, bookings):
    root.mkdir()
    captured, absent = [], []
    for s in swimmers:
        row = dict.fromkeys(FILE_HEADERS[STUDENTS_FILE], "")
        row.update(
            {
                "Student ID": s["swimmer_id"],
                "Student First Name": s["first_name"],
                "Student Last Name": s["last_name"],
                "Status": "Active",
                "Age": s["age"],
                "Skill Level": s["skill_level"],
                "Special Needs": s["special_needs_details"],
                "Notes": s["notes"],
            }
        )
        if s["has_special_needs"] == "":
            del row["Special Needs"]
            absent.append(row)
        else:
            captured.append(row)
    _write(root / "students.csv", captured)
    _write(root / "students_without_needs.csv", absent)
    _write(
        root / "enrollments.csv",
        [
            dict(
                swimmer_id=row[key],
                class_id=row["class_id"],
                instructor_id="",
                class_name=f"Synthetic {row['class_id']}",
                session="Synthetic",
                status="active",
            )
            for row in bookings
            for key in ("swimmer_1_id", "swimmer_2_id")
            if row[key]
        ],
    )


def generate(root: Path, seed: int = 11, *, unassigned_case: str | None = None) -> None:
    """Create only new files. Never import or refresh an existing data directory."""
    if unassigned_case is not None and unassigned_case not in UNASSIGNED_CASES:
        raise ValueError(f"Unknown unassigned case: {unassigned_case}")
    root.mkdir(mode=0o700)
    swimmers = [
        _swimmer("0101", "001", 2.5, 1),
        _swimmer("0102", "001", 2, 2, 1, "Use visual cues, allow pauses", "prefer Coach I0201"),
        _swimmer("0103", "002", 16, 4),
        _swimmer("0104", "002", 18, 5),
        _swimmer("0105", "003", 8, 3, survey=8),
        _swimmer("0106", "004", 7, 2, notes="avoid Coach I0201"),
        _swimmer("0107", "005", 9, 4),
        _swimmer("0108", "005", "", 4),
        _swimmer("0109", "006", 10, ""),
        _swimmer("0110", "007", 6, 3, needs=""),
        _swimmer("0111", "008", 16, 4),
        _swimmer("0112", "008", 18, 5),
    ]
    bookings = [
        dict(
            class_id=cid,
            day_of_week="Monday",
            start_time="09:00",
            end_time="09:30",
            swimmer_1_id=first,
            swimmer_2_id=second,
            instructor_id="",
        )
        for cid, first, second in [
            ("001", "0101", "0102"),
            ("002", "0103", "0104"),
            ("003", "0105", ""),
            ("004", "0106", ""),
            ("005", "0107", "0108"),
            ("006", "0109", ""),
            ("007", "0110", ""),
            ("008", "0111", "0112"),
        ]
    ]
    pool = [
        _coach("0201", babies=1, adapted=1),
        _coach("0202", adults=1),
        _coach("0203"),
        _coach("0204", babies=1),
    ]
    # Booking 008 is short of capacity in the baseline. Vary one input to
    # exercise each other cause while retaining all eight fixed bookings.
    if unassigned_case == "qualification_failure":
        next(coach for coach in pool if coach["instructor_id"] == "0202")["can_teach_adults"] = 0
    elif unassigned_case == "request_exclusion":
        next(swimmer for swimmer in swimmers if swimmer["swimmer_id"] == "0112")["notes"] = "never Coach I0202"
    elif unassigned_case == "competing_assignment":
        pool.append(_coach("0205"))
    random.Random(seed).shuffle(pool)
    history = [
        dict(swimmer_id=sid, instructor_id=iid, session="Synthetic 1", num_sessions=count)
        for sid, iid, count in [
            ("0101", "0204", 2),
            ("0102", "0204", 2),
            ("0103", "0202", 3),
            ("0104", "0202", 3),
            ("0105", "0203", 4),
            ("0106", "0203", 1),
        ]
    ]
    _write(root / "classes.csv", bookings)
    for name, iid in (("keep", "0201"), ("unsafe", "0204")):
        _write(root / f"{name}.csv", [dict(bookings[0], instructor_id=iid), *bookings[1:]])
    _write(root / "swimmers.csv", swimmers)
    _write(root / "instructors.csv", pool)
    _write(root / "available.csv", [{"instructor_id": p["instructor_id"]} for p in pool])
    _write(root / "historical_pairings.csv", history)
    _raw_variants(root / "raw", swimmers, bookings)
    saved_only = _coach("0299", babies=1, adults=1, adapted=1)
    _database(root / "profiles.db", [*pool, saved_only], history)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=11)
    parser.add_argument("--unassigned-case", choices=UNASSIGNED_CASES)
    args = parser.parse_args()
    directory = Path(tempfile.mkdtemp(prefix="aqua-acceptance-")) / "synthetic"
    generate(directory, args.seed, unassigned_case=args.unassigned_case)
    print(directory)
