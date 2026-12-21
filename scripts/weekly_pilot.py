"""Run an isolated Jackrabbit pilot with a dated availability file."""

import argparse
import csv
import os
from datetime import date
from pathlib import Path

from backend.services.weekly_matching import SUMMARY_FIELDS, generate_slot, prepare_week


def run(args):
    root = args.output.resolve()
    if root.is_relative_to(Path(__file__).resolve().parents[1]):
        raise ValueError("Choose a fresh private output directory outside the checkout")
    root.mkdir(mode=0o700)
    os.environ["AQUA_APP_DATA_DIR"] = str(root)
    os.environ["AQUA_LOG_DIR"] = str(root / "logs")
    from backend import server

    slots, _ = prepare_week(args.bundle, args.availability, args.profiles, args.monday, root, args.history)
    service = server.create_generation_service()
    settings = server.make_default_settings()
    incomplete = False
    with (root / "summary.csv").open("w", encoding="utf-8", newline="") as summary:
        writer = csv.DictWriter(summary, fieldnames=SUMMARY_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for slot in slots:
            if slot["status"] == "ready":
                slot = generate_slot(service, settings, root, slot, args.choice)
            incomplete |= slot["status"] != "complete"
            writer.writerow(slot)
            summary.flush()
            print(slot["date"], slot["start"], slot["status"], flush=True)
    return int(incomplete)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("bundle", "availability", "profiles", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--monday", type=date.fromisoformat, required=True)
    parser.add_argument("--choice", choices=("keep", "reassign"), required=True)
    history = parser.add_mutually_exclusive_group(required=True)
    history.add_argument("--history", type=Path)
    history.add_argument("--no-history", action="store_true")
    args = parser.parse_args()
    try:
        return run(args)
    except (OSError, ValueError, csv.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
