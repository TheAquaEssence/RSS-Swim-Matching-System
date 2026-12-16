"""Regenerate the tracked synthetic bookings for one Wednesday lesson slot."""

from __future__ import annotations

import argparse
import csv
import random
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
DEMO_DIR = REPO_ROOT / "examples" / "demo" / "matching"

# Each booking is supplied explicitly. Legacy pair_id and instructor assignments
# stay blank so the class roster is the only source of group membership.
BOOKINGS = (
    ("00201", "00101", ""),
    ("00202", "00102", ""),
    ("00203", "00103", "00104"),
    ("00204", "00105", "00106"),
)


def _write_csv(name, header, rows):
    with (DEMO_DIR / name).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def _instructors(rng):
    # Keep the two synthetic identities used by the legacy loader examples.
    # Each of the first three instructors has one specialist qualification.
    for iid, first, last, babies, adults, adapted in (
        ("1", "Danielle", "Johnson", True, False, False),
        ("2", "Joshua", "Walker", False, True, False),
        ("00303", "Jill", "Rhodes", False, False, True),
        ("00304", "Patricia", "Miller", False, False, False),
    ):
        colors = rng.sample(range(1, 5), 2)
        styles = rng.sample(range(1, 6), 2)  # Distinct styles, no secondary DIA.
        yield (iid, first, last, *colors, *styles, False, True, babies, adults, adapted)


def main(seed: int = 42) -> None:
    DEMO_DIR.mkdir(parents=True, exist_ok=True)
    _write_csv(
        "classes.csv",
        ("class_id", "day_of_week", "start_time", "end_time",
         "swimmer_1_id", "swimmer_2_id", "instructor_id"),
        [(cid, "Wednesday", "18:30", "19:00", first, second, "")
         for cid, first, second in BOOKINGS],
    )
    _write_csv(
        "instructors.csv",
        ("instructor_id", "first_name", "last_name", "primary_color_id",
         "secondary_color_id", "primary_style_id", "secondary_style_id",
         "is_team_captain", "can_teach_NL", "can_teach_babies", "can_teach_adults",
         "can_teach_adapted"),
        _instructors(random.Random(seed)),
    )
    types = random.Random(seed + 1000).sample(range(1, 8), 5)
    _write_csv(
        "swimmers.csv",
        ("swimmer_id", "first_name", "last_name", "swimmer_type_id",
         "skill_level", "age", "has_special_needs", "notes", "pair_id"),
        [
            ("00101", "Ari", "Brook", types[0], 1, 2, False, "", ""),
            ("00102", "Sam", "Lake", types[1], 5, 18, False, "", ""),
            ("00103", "Kit", "Reed", types[2], 3, 7, False, "", ""),
            ("00104", "Lee", "Marsh", types[3], 4, 9, True, "", ""),
            ("00105", "Jo", "Bay", types[4], 6, 11, False, "", ""),
            ("00106", "Max", "Dale", 8, 6, 12, False, "", ""),
        ],
    )
    _write_csv(
        "historical_pairings.csv",
        ("swimmer_id", "instructor_id", "session", "num_sessions"),
        [
            ("00105", "00304", "2026-Spring", 3),
            ("00106", "00304", "2026-Spring", 2),
        ],
    )
    print(f"Wrote synthetic matching demo to {DEMO_DIR} (seed={seed})")


def cli() -> None:
    parser = argparse.ArgumentParser(
        description="Regenerate the tracked solver demo dataset"
    )
    parser.add_argument("--seed", type=int, default=42, help="Base seed (default: 42)")
    main(seed=parser.parse_args().seed)


if __name__ == "__main__":
    cli()
