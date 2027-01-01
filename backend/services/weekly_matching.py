"""Stage each weekly booking once, then use the normal single-slot generation service."""

import csv
import io
import json
import shutil
from copy import deepcopy

from backend import block_store
from backend.services.assessments import apply_saved
from backend.services.booking_review import build_bookings, draft_state
from backend.csv_import import SWIMMERS_INTERNAL_HEADERS, import_students
from backend.history_reduction import history_records, link_problems, numbered_rows
from backend.jackrabbit_bundle import MAX_BUNDLE_BYTES, PAIRINGS_FILE, STUDENTS_FILE, parse_jackrabbit_bundle
from backend.services.instructor_pool import available_for_slot, read_instructor_pool
from backend.services.slot_selection import detect_slots, enrollment_groups
from backend.services.source_readiness import read_history
from backend.services.swimmer_review import member_issues
from backend.weekly_pilot import availability, csv_text, weekly_slots


def prepare_week(bundle_path, availability_path, profiles_path, monday, root, history_path=None,
                 adjustments=None, summary=None, assessments=None, blocks=None):
    with bundle_path.open("rb") as source:
        bundle = parse_jackrabbit_bundle(source.read(MAX_BUNDLE_BYTES + 1))
    warnings = list(bundle.warnings)
    if bundle.staging:
        bundle.staging.save(root)
        warnings.insert(0, bundle.staging.summary)
    profiles = read_instructor_pool(profiles_path, warnings)
    if not profiles or "primary_color_id" not in next(iter(profiles.values())):
        raise ValueError("Supply complete instructor profiles with teaching qualifications")
    swimmers, messages = import_students(
        bundle.files[STUDENTS_FILE], verified_capture_statuses=bundle.format_version >= 2,
        **(bundle.staging.import_options if bundle.staging else {}),
    )
    warnings.extend(messages)
    students = list(csv.DictReader(io.StringIO(swimmers, newline="")))
    warnings.extend(apply_saved(students, assessments or {}))
    (root / "students.csv").write_text(
        csv_text(students, SWIMMERS_INTERNAL_HEADERS), encoding="utf-8", newline="")
    block_store.apply_saved(students, blocks or {})
    if history_path:
        read_history(history_path)
        shutil.copyfile(history_path, root / "history.csv")
    if monday is None:
        links = bundle.files.get(PAIRINGS_FILE, "")
        (root / "links.csv").write_text(links, encoding="utf-8", newline="")
        warnings.extend(link_problems(
            enumerate(bundle.staging.links, 2) if bundle.staging else numbered_rows(links))[1])
        pool = {iid for iid, row in profiles.items() if available_for_slot(row)}
        reports = []
        found, notices, scope = detect_slots(bundle, pool, adjustments)
        if bundle.staging:
            resolved = {cid for cid, schedule in scope.schedules.items() if not schedule.problem}
            warnings = [w for w in warnings if bundle.staging.schedule_warnings.get(w) not in resolved]
        warnings.extend(notices)
        if summary is not None:
            summary.extend(scope.summary())
        for slot, meta in found:
            if slot:
                staged = _stage_slot(slot, root, profiles, students, meta["index"])
                if staged["status"] == "review":
                    staged.update(status="blocked", blocked_members={
                        **enrollment_groups(slot.links),
                        **{cid: item["ids"] for cid, item in staged.get("held_rosters", {}).items()}})
                    staged["bookings"] = len(staged["blocked_members"])
                meta.update(staged)
            reports.append(meta)
    else:
        ranges = availability(availability_path.read_text(encoding="utf-8-sig"), monday)
        slots, notices = weekly_slots(bundle, monday, ranges)
        warnings.extend(notices)
        reports = [_stage_slot(slot, root, profiles, students) for slot in slots]
    (root / "review.json").write_text(json.dumps(warnings, indent=2), encoding="utf-8")
    return reports, warnings


def _stage_slot(slot, root, profiles, students, index=None):
    clock = f"{slot.start // 60:02}:{slot.start % 60:02}"
    folder = root / f"{slot.day}_{clock.replace(':', '')}"
    if index is not None:
        folder = root / f"slot_{index}"
    folder.mkdir()
    ids = {link["swimmer_id"].strip() for link in slot.links}
    selected = [student for student in students if student["swimmer_id"] in ids]
    staff = [profiles[i] for i in sorted(slot.pool) if i in profiles and available_for_slot(profiles[i])]
    report = dict(date=slot.day.isoformat(), start=clock, classes=len({r["class_id"] for r in slot.rows}),
                  enrolled=len(ids), available=len(staff), assigned_groups=0, status="ready",
                  bookings=len({r["class_id"].strip() for r in slot.links}), messages=[], exported=False)
    for name, rows in (("classes_source", slot.rows), ("enrollment", slot.links)):
        if rows:
            (folder / f"{name}.csv").write_text(csv_text(rows, rows[0].keys()), encoding="utf-8", newline="")
    try:
        roster = slot.roster()
        report["messages"].extend(roster.warnings)
        report["held_rosters"] = roster.held
        report["bookings"] = roster.counts["bookings"] + len(roster.held)
        ids = {sid for row in csv.DictReader(io.StringIO(roster.classes_csv, newline=""))
               for sid in (row["swimmer_1_id"], row["swimmer_2_id"]) if sid}
        selected = [student for student in students if student["swimmer_id"] in ids]
        report["enrolled"] = len(ids | {sid for item in roster.held.values() for sid in item["ids"]})
        if slot.overlap:
            raise ValueError("Overlapping slots. Check class times.")
        if not slot.pool:
            raise ValueError("No confirmed availability for the full slot.")
        if not slot.pool.issubset(profiles):
            raise ValueError("Availability includes unknown instructor IDs.")
        if not selected and (index is None or not ids):
            raise ValueError("No active swimmer profiles for this slot.")
        if not staff:
            raise ValueError("No eligible staff records.")
        for name, text in {
            "classes": roster.classes_csv,
            "swimmers": csv_text(selected, [*SWIMMERS_INTERNAL_HEADERS, block_store.FIELD]),
            "instructors": csv_text(staff, staff[0].keys()),
        }.items():
            (folder / f"{name}.csv").write_text(text, encoding="utf-8", newline="")
    except ValueError as error:
        report["status"] = "review"
        report["messages"].append(str(error))
        (folder / "review.json").write_text(json.dumps({"error": str(error)}), encoding="utf-8")
    return report


def _read(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def slot_folder(root, report):
    if "index" in report:
        return root / f"slot_{report['index']}"
    return root / (report["date"] + "_" + report["start"].replace(":", ""))


def generate_slot(service, settings, root, report, choice, *, review_history=None):
    folder = slot_folder(root, report)
    snapshot = deepcopy(settings)
    history = root / "history.csv"
    if review_history is not None:
        snapshot.pop("weekly_session_ids", None)
        history = folder / "review_history.csv"
        history.write_text(review_history, encoding="utf-8", newline="")
    if "index" in report:
        students, classes = (_read(folder / f"{name}.csv") for name in ("confirmed", "classes"))
        report = dict(report, evidence={row["class_id"]: [list(item) for item in member_issues(row, students)]
                                        for row in classes})
    # The preview already explains empty history once for the whole import.
    notice_shown = "index" in report or not history.exists() or not history_records(history.read_text(encoding="utf-8-sig"))
    snapshot.update(review_issues="index" in report, assessments_applied=True, use_db_instructors=False, assignment_choice=choice, history_notice_shown=notice_shown,
                    history_source="csv" if history.exists() else "none")
    files = snapshot["last_selected_files"]
    files["historical_pairings"] = str(history) if history.exists() else ""
    for name in ("classes", "swimmers", "instructors"):
        files[name] = str(folder / f"{name}.csv")
    if "index" in report:
        files["swimmers"] = str(folder / "confirmed.csv")
    ids = snapshot.pop("weekly_session_ids", None)
    if ids is not None:
        snapshot["history_source"] = "database"
    result = service.generate(snapshot, selected_session_ids=ids or [])
    payload = result.payload
    source_messages = report.get("source_messages", report["messages"])
    review = {"job": result.job_id, "warnings": source_messages + payload.get("warnings", [])}
    updated = dict(report, status="review", messages=review["warnings"])
    if payload.get("ok"):
        job = service.deps.jobs_dir / result.job_id
        temp = folder / "filled.tmp"
        shutil.copyfile(job / "classes_filled.csv", temp)
        temp.replace(folder / "classes_filled.csv")
        if "index" in report:
            updated.update(results=build_bookings(report, payload, choice), stale=False, finalized=False,
                           changes=[], invalid={}, review_state="Draft")
            updated["score_summary"] = payload.get("summary", {})
            updated["decisions"] = [
                f"Booking {m['class_id']} · {m['reason']}" for m in payload["matches"]
                if m.get("decision_reasons")
            ]
            reasons = [g.get("reason_code") for g in payload.get("unassigned_groups", [])
                       if g["class_id"] in updated["results"]]
            updated["held"] = sum(code in ("missing_required_information", "pair_limits") for code in reasons)
            updated["shortage"] = sum(code in ("capacity_shortage", "competing_assignment") for code in reasons)
            updated["other_unassigned"] = len(reasons) - updated["held"] - updated["shortage"]
        updated.update(assigned_groups=len(payload["matches"]), exported=True)
        if "index" in report:
            updated["review_state"] = draft_state(updated)
        if updated["assigned_groups"] == report["bookings"] and not source_messages:
            updated["status"] = "complete"
        elif updated["assigned_groups"] < report["bookings"]:
            updated["messages"].append("Some bookings are unassigned. Review the booking reasons.")
    else:
        review["error"] = payload.get("error", "Generation failed")
        updated["messages"].append(review["error"])
    (folder / "review.json").write_text(json.dumps(review, indent=2), encoding="utf-8")
    return updated


SUMMARY_FIELDS = ("date", "start", "classes", "enrolled", "available", "assigned_groups", "status", "bookings")
