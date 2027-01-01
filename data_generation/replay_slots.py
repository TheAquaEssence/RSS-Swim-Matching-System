"""Match past slots again from a Jackrabbit export and compare each booking with what staff did.

The replay removes the staff assignments, and past classes from after a swimmer's booking began,
before matching. The pool is the staff who taught the slot's bookings, because Jackrabbit does not
show who else was free. Qualifications and teaching profiles are today's, not those of that time.
"""

import argparse
import csv
import io
import json
import os
from collections import Counter, defaultdict
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

from backend import request_notes
from backend.csv_import import import_classes
from backend.history_reduction import history_csv
from backend.jackrabbit_bundle import (
    CLASSES_FILE, PAIRINGS_FILE, PAST_CLASSES_FILE, parse_jackrabbit_bundle,
)
from backend.past_classes import _day, merge_past_classes
from backend.services.instructor_pool import read_instructor_pool
from backend.services.slot_review import describe_slots, review_selection
from backend.services.slot_selection import detect_slots, enrollment_groups
from backend.services.source_readiness import instructor_reference_paths
from backend.services.weekly_matching import generate_slot, prepare_week
from backend.weekly_pilot import csv_text
from core.scoring import CompatibilityScorer
from solvers.python_cpsat.engine.booking_scores import score_members
from solvers.python_cpsat.engine.claim_plan import best_count
from solvers.python_cpsat.engine.data_loader import DataLoader
from solvers.python_cpsat.engine.fixed_class_workflow import continuity_pass_fixed_rosters
from solvers.python_cpsat.engine.hard_constraints import instructor_qualification_gaps

REASONS = {
    "same": "Same instructor as staff",
    "no_reference": "The export does not name one staff instructor",
    "held": "The app held this booking for review",
    "no_record": "The staff instructor has no usable record in the instructor file",
    "not_qualified": "The staff instructor is not recorded as qualified for this booking",
    "kept_recent": "The app kept the swimmer's most recent instructor",
    "lost_claim": "The staff instructor was also another swimmer's most recent instructor, with a stronger claim",
    "needed_recent": "The app kept the staff instructor with a returning swimmer from another booking",
    "used_backup": "The app used a past instructor with a stronger history",
    "needed_backup": "The app gave the staff instructor to another booking they had taught before",
    "coverage": "The app moved a past instructor so that more swimmers had a lesson",
    "left_open": "No other qualified staff were left for this booking",
    "no_basis": "No teaching history or fit scores separate the two instructors",
    "fit": "The app chose the better overall fit",
    "unexplained": "No rule explains this difference",
}
FIELDS = ("slot", "class_id", "class_name", "swimmers", "staff_instructor", "app_instructor", "result", "reason",
          "staff_history", "app_history", "request_note")


def _rows(text):
    return list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"), newline="")))


def _rewrite(rows, original):
    return csv_text(rows, next(csv.reader(io.StringIO(original.lstrip("\ufeff"), newline=""))))


def known_at_start(raw):
    """Return the export as it stood before each booking began, with the staff choices held apart.

    A class that was still running then ends the day before the booking.
    """
    data = json.loads(raw)
    bundle = parse_jackrabbit_bundle(raw)
    if bundle.format_version != 4:
        raise ValueError("Export this slot again with past classes included.")
    files = dict(bundle.files)
    opened = {row["class_id"]: row["start_date"] for row in _rows(import_classes(files[CLASSES_FILE])[0])}
    if not all(opened.values()):
        raise ValueError("Every class needs a start date.")
    links = [r for r in _rows(files[PAIRINGS_FILE]) if r["status"].strip().lower() != "archived"]
    members = enrollment_groups(links)
    first: dict[str, str] = {}
    for cid, ids in members.items():
        if cid in opened:
            for sid in ids:
                first[sid] = min(opened[cid], first.get(sid, opened[cid]))

    classes = _rows(files[CLASSES_FILE])
    staff: dict[str, set] = defaultdict(set)
    for row in classes:
        staff[row["Class ID"].strip()].update(filter(None, [row["instructor_id"].strip()]))
        row["instructor_id"] = row["Instructors"] = ""
    for row in links:
        row["instructor_id"] = ""

    past, later = [], 0
    for row in _rows(files[PAST_CLASSES_FILE]):
        cutoff = first.get(row["swimmer_id"])
        starts = [day for day in (_day(row["enroll_date"]), _day(row["class_start_date"])) if day]
        ends = [day for day in (_day(row["drop_date"]), _day(row["class_end_date"])) if day]
        if cutoff and starts and max(starts).isoformat() >= cutoff:
            later += 1
            continue
        if cutoff and ends and min(ends).isoformat() >= cutoff:
            # Staff could not know how it ended, only that the swimmer was still in it.
            row["drop_date"] = _before(cutoff)
            row["drop_reason"] = ""
        past.append(row)

    files[CLASSES_FILE] = _rewrite(classes, files[CLASSES_FILE])
    files[PAIRINGS_FILE] = _rewrite(links, files[PAIRINGS_FILE])
    files[PAST_CLASSES_FILE] = _rewrite(past, files[PAST_CLASSES_FILE])
    return json.dumps(dict(data, files=files)).encode("utf-8"), dict(staff), later


def _before(day):
    last = date.fromisoformat(day) - timedelta(days=1)
    return f"{last:%m/%d/%Y}"


class Replay:
    """One finished slot. The checks use its own inputs and never its explanations."""

    def __init__(self, singles, pairs, staff, history, evidence, chosen, scorer, loader):
        self.members = {row.class_id: members for row, *members in [*singles, *pairs]}
        self.types = {row.class_id: row.booking_type for row, *_ in [*singles, *pairs]}
        self.staff = {person.instructor_id: person for person in staff}
        self.evidence, self.chosen, self.scorer, self.loader = evidence, chosen, scorer, loader
        self.plan = continuity_pass_fixed_rosters(singles, pairs, staff, history, evidence=evidence)
        self.allowed = {cid: {iid for iid, person in self.staff.items()
                              if not any(instructor_qualification_gaps(m, person) for m in members)}
                        for cid, members in self.members.items()}

    @classmethod
    def of_job(cls, job):
        result, evidence = (json.loads((job / name).read_text(encoding="utf-8"))
                            for name in ("result.json", "history_evidence.json"))
        loader = DataLoader.from_files(
            job / "classes_eligible.csv", job / "swimmers_eligible.csv", job / "instructors_eligible.csv",
            job / "history_eligible.csv", job / "reference_inputs")
        return cls(*loader.get_fixed_class_entities(), loader.get_all_instructors(), loader.historical_pairings,
                   evidence, {m["class_id"]: m["instructor_id"] for m in result["matches"]},
                   CompatibilityScorer(loader.color_rankings, loader.style_rankings), loader)

    def can_cover(self, cid, fixed, without=()):
        """Look for a way to staff one more booking while every ``fixed`` booking keeps its instructor."""
        taught_by = {iid: c for c, iid in self.chosen.items() if c != cid and iid not in without}
        seen = set(without) | {self.chosen[c] for c in fixed if c in self.chosen}

        def free(booking):
            for iid in sorted(self.allowed[booking] - seen):
                seen.add(iid)
                if iid not in taught_by or free(taught_by[iid]):
                    return True
            return False

        return free(cid)

    def problems(self):
        """Check the result against the matching rules, one exchange at a time."""
        plan, chosen, found = self.plan, self.chosen, []
        protected = {cid for cid, iid in chosen.items() if (cid, iid) in plan.ranks}
        if len(set(chosen.values())) != len(chosen):
            found.append("an instructor has two bookings")
        found += [f"booking {cid}: instructor {iid} is not allowed" for cid, iid in chosen.items()
                  if iid not in self.allowed.get(cid, ())]
        taught_by = {iid: cid for cid, iid in chosen.items()}
        for (cid, iid), rank in plan.ranks.items():
            if chosen.get(cid) == iid:
                continue
            rivals = [(cid, chosen.get(cid)), (taught_by.get(iid), iid)]
            if not any(plan.ranks.get(edge, ()) >= rank for edge in rivals if edge in plan.ranks):
                found.append(f"booking {cid}: lost its most recent instructor {iid} to a weaker claim")
            other = taught_by.get(iid)
            if (self.types[cid] == "unknown" and len(self.members[cid]) == 1 and len(self.members.get(other, ())) == 2
                    and plan.ranks.get((other, iid), ())[:1] == rank[:1]):
                found.append(f"booking {cid}: tied with booking {other} for instructor {iid}, but its type is unknown, "
                             "so private could not win")
        found += [f"booking {cid}: left open, but qualified staff could cover it" for cid in self.members
                  if cid not in chosen and self.can_cover(cid, protected)]
        for (cid, iid), rank in plan.backups.items():
            now = plan.backups.get((cid, chosen.get(cid)))
            if cid not in chosen or cid in protected or chosen[cid] == iid or (now and now >= rank):
                continue
            other = taught_by.get(iid)
            if other in protected:
                continue
            strong = {c for c, i in chosen.items() if plan.backups.get((c, i), (0,)) >= rank} | protected
            if other is None or (other not in strong and self._swap_covers(cid, iid, other, strong)):
                found.append(f"booking {cid}: past instructor {iid} was free to teach it")
        return found

    def _swap_covers(self, cid, iid, other, strong):
        """Give ``iid`` to ``cid`` and test whether the booking they leave can still be covered."""
        before = self.chosen
        self.chosen = {**{c: i for c, i in before.items() if c != other}, cid: iid}
        try:
            return self.can_cover(other, strong | {cid}, without={iid})
        finally:
            self.chosen = before

    def history(self, cid, iid):
        """Say what the instructor was to these swimmers when the booking began."""
        parts = []
        for member in self.members.get(cid, ()):
            info = self.evidence.get(member.swimmer_id, {})
            past = info.get("backups", {}).get(iid)
            if info.get("instructor_id") == iid:
                parts.append(f"most recent ({best_count(info['counts'])[1]} lessons)")
            elif past:
                parts.append(f"past ({best_count(past['counts'])[1]} lessons)")
        return ", ".join(parts)

    def reason(self, cid, reference):
        """Name the rule behind a result. The first rule that decided it wins."""
        plan, chosen = self.plan, self.chosen.get(cid)
        if not reference:
            return "no_reference"
        if cid not in self.members:
            return "held"
        if chosen == reference:
            return "same"
        if reference not in self.staff:
            return "no_record"
        if reference not in self.allowed[cid]:
            return "not_qualified"
        elsewhere = next(((c, i) for c, i in self.chosen.items() if i == reference), None)
        if (cid, chosen) in plan.ranks:
            return "kept_recent"
        if elsewhere in plan.ranks:
            return "lost_claim" if (cid, reference) in plan.ranks else "needed_recent"
        if (cid, reference) in plan.ranks:
            return "unexplained"
        if not chosen:
            return "left_open"
        mine, theirs = plan.backups.get((cid, chosen), ()), plan.backups.get((cid, reference), ())
        if mine > theirs:
            return "used_backup"
        if elsewhere in plan.backups:
            return "needed_backup"
        if theirs > mine:
            return "coverage"
        people = [self.members[cid], *([self.members[elsewhere[0]]] if elsewhere else [])]
        scores = [score_members(group, self.staff[iid], self.scorer, self.loader)[0]
                  for group in people for iid in (chosen, reference)]
        return "no_basis" if all(score is None for score in scores) else "fit"


def replay(raw, profiles_path, root):
    """Replay every supported slot in one export. Return a row per booking, rule problems and counts."""
    from backend import server

    notes = request_notes.read(parse_jackrabbit_bundle(raw))
    past_raw, references, later = known_at_start(raw)
    bundle = parse_jackrabbit_bundle(past_raw)
    profiles = read_instructor_pool(profiles_path, [])
    history, _ = merge_past_classes(history_csv([]), bundle.files[PAST_CLASSES_FILE])
    service, settings = server.create_generation_service(), server.make_default_settings()
    traits = instructor_reference_paths(settings, service.deps.resolve_from_root)
    rows, problems, counts = [], [], Counter(later_classes_left_out=later)
    for slot, meta in detect_slots(bundle, set(profiles))[0]:
        if not slot:
            counts["unsupported_bookings"] += meta["bookings"]
            continue
        index, ids = meta["index"], {row["class_id"] for row in slot.rows}
        taught = {iid for cid in ids for iid in references.get(cid, ())}
        folder = root / f"replay_{index}"
        folder.mkdir()
        (folder / "export.json").write_bytes(past_raw)
        (folder / "source_history.csv").write_text(history, encoding="utf-8", newline="")
        pool = [profiles[iid] for iid in sorted(taught & profiles.keys())]
        label = f"{meta['weekday']} {meta['start']} {meta['term']}"
        if not pool:
            problems.append(f"{label}: none of the staff who taught this slot are in the instructor file")
            continue
        (folder / "pool.csv").write_text(csv_text(pool, pool[0].keys()), encoding="utf-8", newline="")
        slots, _ = prepare_week(folder / "export.json", None, folder / "pool.csv", None, folder,
                                folder / "source_history.csv")
        describe_slots(folder, slots)
        staged = slots[index]
        if staged["status"] != "unprocessed":
            problems.append(f"{label}: could not be matched. {' '.join(staged['messages'])}")
            continue
        review_selection(folder, slots, {str(index): dict(default="reassign", bookings={})}, traits)
        service.deps = replace(service.deps, jobs_dir=folder, set_last_job_dir=lambda path: None)
        done = generate_slot(service, settings, folder, slots[index], slots[index]["choices"])
        if "results" not in done:
            problems.append(f"{label}: could not be matched. {' '.join(done['messages'])}")
            continue
        job, = [path.parent for path in folder.rglob("result.json")]
        found = Replay.of_job(job)
        problems += [f"{label}: {text}" for text in found.problems()]
        for cid, booking in done["results"].items():
            named = references.get(cid, set())
            reference = next(iter(named)) if len(named) == 1 else ""
            members = staged["membership"].get(cid, [])
            code = found.reason(cid, reference)
            counts[code] += 1
            counts["bookings_the_app_left_open"] += not booking["instructor"]
            rows.append(dict(
                slot=label, class_id=cid, class_name=meta["names"].get(cid, ""), swimmers=" ".join(members),
                staff_instructor=reference, app_instructor=booking["instructor"],
                result="Same" if code == "same" else "Not compared" if code in ("no_reference", "held")
                else "Different" if booking["instructor"] else "Left open",
                reason=REASONS[code], staff_history=found.history(cid, reference),
                app_history=found.history(cid, booking["instructor"]),
                request_note="Read the note" if any(sid in notes for sid in members) else ""))
    return rows, problems, counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("bundle", "profiles", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    root = args.output.resolve()
    if root.is_relative_to(Path(__file__).resolve().parents[1]):
        parser.error("Choose a new private output folder outside the repository.")
    try:
        root.mkdir(mode=0o700)
        os.environ["AQUA_APP_DATA_DIR"] = str(root)
        os.environ["AQUA_LOG_DIR"] = str(root / "logs")
        rows, problems, counts = replay(args.bundle.read_bytes(), args.profiles, root)
        (root / "comparison.csv").write_text(csv_text(rows, FIELDS), encoding="utf-8-sig", newline="")
        (root / "problems.txt").write_text("\n".join(problems), encoding="utf-8")
    except (OSError, ValueError, csv.Error) as exc:
        parser.error(str(exc))
    # Counts only. Each record stays in the private folder.
    for code, count in sorted(counts.items()):
        print(f"{count:5}  {REASONS.get(code, code.replace('_', ' ').capitalize())}")
    print(f"{len(problems):5}  Rule problems")
    return int(bool(problems or counts["unexplained"]))


if __name__ == "__main__":
    raise SystemExit(main())
