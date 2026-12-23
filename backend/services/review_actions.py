"""Prepare review changes on copies. Only the router publishes confirmed proposals."""

import hashlib
import json
import secrets
import shutil
from copy import deepcopy
from dataclasses import replace
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal, NotRequired, TypedDict

from backend.history_reduction import history_csv, history_records
from backend.services.assignment_choice import QualificationGap, keep_validator
from backend.services.booking_review import outstanding, reconcile, retain_draw
from backend.services.generation_service import GenerationService
from backend.services.slot_review import rows
from backend.services.source_readiness import instructor_reference_paths, selected_path
from backend.services.swimmer_review import REVIEW_HEADERS, member_issues, member_needs, review_students
from backend.services.weekly_matching import generate_slot, slot_folder
from backend.weekly_pilot import csv_text
from core.age import parse_day
from core.reference_snapshot import REFERENCE_KEYS
from core.swimmer_types import NON_RESPONSE_SWIMMER_TYPE_ID
from solvers.python_cpsat.engine.partial_roster import prepare_partial_roster


ReviewAction = Literal[
    "manual",
    "lock",
    "unlock",
    "accept",
    "acknowledge",
    "correct",
    "regenerate",
    "finalize",
    "undo",
    "export",
]


class Action(TypedDict):
    version: str
    action: ReviewAction
    scope: dict[str, list[str]]
    instructor: NotRequired[str]
    issue: NotRequired[str]
    swimmer: NotRequired[str]
    field: NotRequired[
        Literal["age", "swimmer_type_id", "has_special_needs", "dob", "history"]
    ]
    value: NotRequired[str]
    missing: NotRequired[bool]


class Confirm(TypedDict):
    token: str
    apply: bool


def personality_types(settings):
    path = Path(selected_path(settings, "swimmer_types"))
    return [dict(id=row["swimmer_type_id"], name=row["swimmer_type_name"]) for row in rows(path)]


def fingerprint(root, slots, profiles=None, *, preview=False):
    """Use only known local paths, including when reopening a checkpoint."""
    def digest(paths):
        result = hashlib.sha256()
        for path in paths:
            if path.resolve() != path.absolute():
                raise ValueError("Invalid staged input path")
            result.update(hashlib.sha256(path.read_bytes()).digest() if path.exists() else b"-")
        return result.hexdigest()

    shared = [root / (key + ".csv") for key in REFERENCE_KEYS]
    inputs = {"shared": digest([*shared, root / "history.csv"])}
    if profiles is not None:
        inputs["profiles"] = hashlib.sha256(profiles.encode("utf-8")).hexdigest()
    for slot in slots:
        if "membership" in slot:
            confirmed = "results" in slot or (preview and slot["status"] == "ready")
            students = "confirmed.csv" if confirmed else "swimmers.csv"
            inputs[str(slot["index"])] = digest(
                slot_folder(root, slot) / name for name in (students, "classes.csv", "instructors.csv")
            )
    return inputs


def checkpoint(current, report):
    root = current["root"]
    stored = dict(report, input_digests=current["inputs"]) if report.get("shared") else report
    temp = root / "week.tmp"
    temp.write_text(json.dumps(stored), encoding="utf-8")
    temp.replace(root / "week.json")


def remaining_undo(undo, protected):
    """Preserve the chronological snapshots of every still-editable slot."""
    steps = [{i: slot for i, slot in step.items() if i not in protected} for step in undo]
    return [step for step in steps if step]


def corrected_students(folder, slot):
    """Apply the current corrections for this booking."""
    generated = "results" in slot
    students = rows(folder / ("confirmed.csv" if generated else "swimmers.csv"))
    return review_students(students, rows(folder / "classes.csv"), slot.get("corrections"), confirmed=generated)


def write_students(path, students):
    path.write_text(csv_text(students, REVIEW_HEADERS), encoding="utf-8", newline="")


def history_for(root, slot):
    path = root / "history.csv"
    text = path.read_text(encoding="utf-8-sig") if path.exists() else history_csv([])
    overrides = {
        sid: data["history"] for sid, data in slot.get("corrections", {}).items() if "history" in data
    }
    if not overrides:
        return text
    records = []
    for (sid, iid, term), events in history_records(text).items():
        if sid not in overrides:
            for kind, start, role, cid, count in events:
                records.append(
                    dict(
                        swimmer_id=sid,
                        instructor_id=iid,
                        session=term,
                        num_sessions=count,
                        evidence=kind,
                        slot_start=start,
                        role=role,
                        class_id=cid,
                        history_version="1",
                    )
                )
    for sid, value in overrides.items():
        if value:
            parts = value.split(",")
            if len(parts) != 3:
                raise ValueError("Enter instructor ID, term and lesson count separated by commas.")
            iid, term, count = map(str.strip, parts)
            records.append(
                dict(
                    swimmer_id=sid,
                    instructor_id=iid,
                    session=term,
                    num_sessions=count,
                    evidence="reported",
                    history_version="1",
                )
            )
    text = history_csv(records)
    history_records(text)
    return text


def validate(root, slot, refs, *, correcting=False):
    """Check the combined slot, including locked assignments and held partners."""
    folder = slot_folder(root, slot)
    classes = {r["class_id"]: r for r in rows(folder / "classes.csv")}
    with TemporaryDirectory(dir=root) as scratch:
        path = Path(scratch) / "students.csv"
        write_students(path, corrected_students(folder, slot))
        staff = folder / "instructors.csv"
        check = keep_validator(path, staff, refs)
        partial = prepare_partial_roster(
            folder / "classes.csv",
            path,
            staff,
            None,
            scratch,
            reference_paths=refs,
            require_fixed_roster=True,
            preview=True,
        )
        invalid = {cid: group["reason"] for cid, group in partial.groups.items() if group["ids"]}
        occupied = set()
        for cid, booking in slot.get("results", {}).items():
            row = classes[cid]
            if [v for v in (row["swimmer_1_id"], row["swimmer_2_id"]) if v] != slot["membership"][cid]:
                raise ValueError("Booking membership changed. Import again.")
            iid = booking["instructor"]
            if not iid:
                continue
            if iid in occupied:
                raise ValueError("Instructor already assigned. Check locked bookings.")
            occupied.add(iid)
            try:
                check(row, iid)
                if cid in invalid:
                    raise ValueError(invalid[cid])
            except ValueError as exc:
                if not correcting:
                    raise
                invalid[cid] = str(exc)
        return invalid


def requirement_changes(root, before, after):
    """Check both swimmers in every booking whose details differ, on that booking's own dates."""
    was, now = ({sid: {k: v for k, v in fields.items() if k != "history"}
                 for sid, fields in slot.get("corrections", {}).items()} for slot in (before, after))
    changed = {sid for sid in was.keys() | now.keys() if was.get(sid, {}) != now.get(sid, {})}
    if not changed:
        return []
    folder = slot_folder(root, before)
    old, new = ({s["swimmer_id"]: s for s in corrected_students(folder, slot)} for slot in (before, after))
    found = []
    for row in rows(folder / "classes.csv"):
        ids = before["membership"].get(row["class_id"], [])
        if not changed.intersection(ids):
            continue
        prior, fresh = ({code: (text, facts) for code, text, facts in member_issues(row, list(students.values()))}
                        for students in (old, new))
        found.append(dict(
            booking=row["class_id"],
            members=[dict(swimmer_id=sid, before=member_needs(old[sid], row), after=member_needs(new[sid], row))
                     for sid in ids if sid in old and sid in new],
            warnings=[dict(code=code, before=prior.get(code, (None,))[0], after=fresh.get(code, (None,))[0])
                      for code in [*prior, *(c for c in fresh if c not in prior)] if prior.get(code) != fresh.get(code)],
        ))
    return found


def alternatives(root, slot, cid, pool, refs):
    """Name who could teach one booking now. A preview still checks the whole slot again."""
    folder = slot_folder(root, slot)
    row = next(r for r in rows(folder / "classes.csv") if r["class_id"] == cid)
    holders = {b["instructor"]: other for other, b in slot["results"].items() if b["instructor"]}
    found = []
    with TemporaryDirectory(dir=root) as scratch:
        path = Path(scratch) / "students.csv"
        write_students(path, corrected_students(folder, slot))
        check = keep_validator(path, folder / "instructors.csv", refs)
        for iid in pool:
            if iid == slot["results"][cid]["instructor"]:
                continue
            gaps, unknown, eligible = [], [], True
            try:
                check(row, iid)
            except QualificationGap as exc:
                gaps, unknown, eligible = exc.gaps, exc.unknown, False
            except ValueError:
                eligible = False
            holder = holders.get(iid)
            found.append(dict(instructor_id=iid, eligible=eligible, missing=gaps, unknown=unknown, booking=holder,
                              locked=bool(holder and slot["results"][holder]["lock"])))
    return found


def solve(root, settings, deps, slot):
    """Freeze just the locks in a disposable copy and run the normal isolated worker."""
    source = slot_folder(root, slot)
    locks = {c: b for c, b in slot["results"].items() if b["lock"] and c not in slot["invalid"]}
    with TemporaryDirectory(dir=root) as scratch:
        temp = Path(scratch)
        folder = slot_folder(temp, slot)
        folder.mkdir()
        classes = rows(source / "classes.csv")
        for row in classes:
            locked = locks.get(row["class_id"])
            row.update(
                instructor_id=locked["instructor"] if locked else "",
                instructor_name="",
                existing_assignments="[]",
            )
        (folder / "classes.csv").write_text(csv_text(classes, classes[0]), encoding="utf-8", newline="")
        write_students(folder / "confirmed.csv", corrected_students(source, slot))
        shutil.copyfile(source / "instructors.csv", folder / "instructors.csv")
        snapshot = deepcopy(settings)
        snapshot.pop("weekly_session_ids", None)
        if (root / "history.csv").exists() or any(
            "history" in v for v in slot.get("corrections", {}).values()
        ):
            (temp / "history.csv").write_text(history_for(root, slot), encoding="utf-8")
        service = GenerationService(replace(deps, jobs_dir=temp, set_last_job_dir=lambda path: None))
        result = generate_slot(
            service, snapshot, temp, dict(slot, exported=False), dict.fromkeys(locks, "keep")
        )
        if not result["exported"]:
            raise ValueError(result["messages"][-1])
        for cid, prior in locks.items():
            new = result["results"][cid]
            if new["instructor"] != prior["instructor"]:
                raise ValueError("Solver did not preserve a required lock.")
            new["lock"] = prior["lock"]
            if prior["lock"] == "Manual choice":
                new["origin"] = "Manual choice"
            elif prior["origin"] == "continuity" and prior["history"] != new["history"]:
                new["origin"] = "Staff lock"
            else:
                new["origin"] = prior["origin"]
            new["reason"] = new["reason"].replace(
                "Pre-assigned: instructor already filled in class", prior["lock"]
            )
        retain_draw(slot, result)
        result["review_changes"] = reconcile(slot["results"], result["results"])
        return result, (folder / "classes_filled.csv").read_bytes()


def recorded_value(root, slot, student, field):
    """What this slot uses now, after its earlier corrections."""
    if field != "history":
        return student[field]
    return " | ".join(
        f"{iid}, {term}, "
        + (f"{count} reported lessons" if kind == "reported" else f"{kind} {start} {role}".strip())
        for (member, iid, term), events in history_records(history_for(root, slot)).items()
        if member == student["swimmer_id"]
        for kind, start, role, _, count in events
    )


def undone_fields(root, before, after):
    """List each correction that undo would remove or bring back."""
    was, now = before.get("corrections", {}), after.get("corrections", {})
    folder = slot_folder(root, before)
    old, new = ({s["swimmer_id"]: s for s in corrected_students(folder, slot)} for slot in (before, after))
    return [
        dict(slot=before["index"], booking=next(c for c, ids in before["membership"].items() if sid in ids),
             swimmer=sid, field=field, before=recorded_value(root, before, old[sid], field),
             after=recorded_value(root, after, new[sid], field), conflict=False)
        for sid in sorted(was.keys() | now.keys())
        for field in sorted(was.get(sid, {}).keys() | now.get(sid, {}).keys())
        if was.get(sid, {}).get(field) != now.get(sid, {}).get(field)
    ]


def correct(root, settings, slot, ids, body, preview):
    sid = body.get("swimmer")
    field = body.get("field")
    value = body.get("value", "").strip()
    if not field or not sid or "value" not in body or len(value) > 10000 or "\x00" in value:
        raise ValueError("Choose a swimmer and a valid field value.")
    if field == "swimmer_type_id" and value not in {r["id"] for r in personality_types(settings)}:
        raise ValueError("Choose an existing personality type.")
    if field == "has_special_needs" and value not in ("0", "1"):
        raise ValueError("Select yes or no for adapted teaching.")
    if field == "age":
        try:
            years = float(value)
        except ValueError:
            years = -1
        if not 0 <= years <= 100:
            raise ValueError("Enter age in years from 0 to 100.")
    if field == "dob" and not ((born := parse_day(value)) and 1900 <= born.year and born <= date.today()):
        raise ValueError("Enter the date of birth as YYYY-MM-DD.")
    if len(ids) != 1 or sid not in slot["membership"][ids[0]]:
        raise ValueError("Choose only bookings for this swimmer.")
    student = next(
        (s for s in corrected_students(slot_folder(root, slot), slot) if s["swimmer_id"] == sid), None
    )
    if not student:
        raise ValueError("Missing swimmer profile. Correct the source and import again.")
    old = recorded_value(root, slot, student, field)
    missing = not old or (field == "swimmer_type_id" and old == NON_RESPONSE_SWIMMER_TYPE_ID)
    change = dict(
        slot=slot["index"],
        booking=ids[0],
        swimmer=sid,
        field=field,
        before=old,
        after=value,
        conflict=not missing and old != value,
    )
    preview["fields"].append(change)
    if old == value or (body.get("missing") and not missing):
        return False
    slot.setdefault("corrections", {}).setdefault(sid, {})[field] = value
    if field == "history":
        history_for(root, slot)
    if "results" in slot:
        slot["changes"].append(change)
        slot.update(stale=True, review_state="Draft · Outdated")
    else:
        slot["review_state"] = "Unprocessed · Corrected"
    return True


def change_booking(booking, action, body):
    if action == "acknowledge":
        issues = [
            i
            for i in outstanding(booking, {"suggested", "required"})
            if body.get("issue") in ("all", i["code"], i["code"].split("/")[0])
        ]
        if not issues:
            return "No matching concern to acknowledge"
        for issue in issues:
            issue["acknowledged"] = True
    elif not booking["instructor"]:
        return "Unassigned"
    elif action == "unlock":
        if not booking["lock"]:
            return "Already unlocked"
        booking["lock"] = ""
    elif booking["lock"]:
        return "Already locked"
    elif action == "accept" and outstanding(booking, {"required", "suggested", "block"}):
        return "Review first"
    else:
        booking["lock"] = "Confirmed" if action == "accept" else "Staff lock"
    return ""


def propose(current, body, deps):
    root, settings, report = current["root"], current["settings"], current["report"]
    refs = instructor_reference_paths(settings, deps.resolve_from_root)
    action = body["action"]
    scope = body["scope"]
    if action == "undo":
        if not current.get("undo"):
            raise ValueError("No change to undo.")
        scope = {
            str(i): list(slot.get("results", slot["membership"])) for i, slot in current["undo"][-1].items()
        }
    if not scope or scope.keys() - {str(i) for i in range(len(report["slots"]))}:
        raise ValueError("Choose current bookings.")
    if action == "manual" and sum(map(len, scope.values())) != 1:
        raise ValueError("Choose one booking to move.")
    preview = dict(
        token=secrets.token_hex(16),
        action=action,
        selected=sum(map(len, scope.values())),
        eligible=0,
        excluded=[],
        slots=[],
        fields=[],
    )
    updates, files = {}, {}
    for key, ids in scope.items():
        index = int(key)
        original = report["slots"][index]
        slot = deepcopy(original)
        results = slot.get("results", {})
        selectable = slot.get("membership", {}) if action in ("correct", "undo") else results
        if not ids or len(set(ids)) != len(ids) or set(ids) - selectable.keys():
            raise ValueError("Select distinct bookings in generated slots.")

        def exclude(reason, bookings=ids, index=index):
            preview["excluded"].append(dict(slot=index, bookings=bookings, reason=reason))

        if slot.get("finalized") and action != "export":
            exclude("Finalized")
            continue
        if slot.get("stale") and action not in ("correct", "regenerate", "undo", "export"):
            exclude("Outdated. Regenerate first.")
            continue
        if action in ("finalize", "regenerate") and set(ids) != results.keys():
            exclude("Choose the whole slot")
            continue
        affected = list(ids)
        alternative = None
        if action == "correct":
            if not correct(root, settings, slot, ids, body, preview):
                exclude("Existing value retained")
                continue
            slot["invalid"] = validate(root, slot, refs, correcting=True)
            if not results:
                updates[index] = slot
                preview["eligible"] += 1
                preview["slots"].append(dict(index=index, affected=affected, proposed=slot, alternative=None,
                                             requirements=requirement_changes(root, original, slot)))
                continue
            slot["held"] = len(slot["invalid"])
            slot["assigned_groups"] = sum(
                bool(b["instructor"]) and c not in slot["invalid"] for c, b in results.items()
            )
            for cid, b in results.items():
                if cid in slot["invalid"]:
                    continue
                if any(i["level"] == "block" for i in b["issues"]):
                    b["issues"] = [i for i in b["issues"] if i["level"] != "block"]
                    b["reason"] = "Required information complete. Regenerate to assign."
        elif action == "export":
            pass
        elif action == "finalize":
            blocked = validate(root, slot, refs)
            pending = [c for c, b in results.items() if outstanding(b, {"required", "block"})]
            if blocked or pending:
                if blocked:
                    exclude("Correct invalid bookings", list(blocked))
                if set(pending) - blocked.keys():
                    exclude("Acknowledge required concerns", sorted(set(pending) - blocked.keys()))
                continue
            slot.update(finalized=True, review_state="Finalized")
        elif action == "undo":
            slot = deepcopy(current["undo"][-1][index])
            preview["fields"].extend(undone_fields(root, original, slot))
        elif action in ("manual", "regenerate"):
            if action == "manual":
                cid = ids[0]
                iid = body.get("instructor")
                if not iid or iid not in report["pool"] or results[cid]["instructor"] == iid:
                    raise ValueError("Choose a different instructor in this pool.")
                if results[cid]["lock"] or any(
                    b["lock"] and b["instructor"] == iid for b in results.values()
                ):
                    raise ValueError("Unlock the conflicting booking first.")
                results[cid].update(instructor=iid, lock="Manual choice", origin="Manual choice")
            slot, files[index] = solve(root, settings, deps, slot)
        else:
            affected = []
            for cid in ids:
                reason = change_booking(results[cid], action, body)
                if reason:
                    exclude(reason, [cid])
                else:
                    affected.append(cid)
            if not affected:
                continue
            if action == "unlock":
                alternative, _ = solve(root, settings, deps, slot)
        updates[index] = slot
        preview["eligible"] += len(affected)
        preview["slots"].append(dict(index=index, affected=affected, proposed=slot, alternative=alternative,
                                     requirements=requirement_changes(root, original, slot)))
    return preview, updates, files


def confirm(current, pending, deps):
    preview, updates, files = pending
    if not updates:
        raise ValueError("No eligible changes.")
    root = current["root"]
    report = deepcopy(current["report"])
    previous = {}
    refs = instructor_reference_paths(current["settings"], deps.resolve_from_root)
    for index, slot in updates.items():
        previous[index] = report["slots"][index]
        invalid = validate(root, slot, refs, correcting=slot.get("stale", True))
        if invalid and slot.get("finalized"):
            raise ValueError("Resolve invalid bookings before finalizing.")
        if index in files:
            slot["export_version"] = secrets.token_hex(16)
            (slot_folder(root, slot) / (slot["export_version"] + ".csv")).write_bytes(files[index])
        report["slots"][index] = slot
    undo = list(current.get("undo", []))
    if preview["action"] == "undo":
        undo.pop()
    elif preview["action"] == "finalize":
        undo = remaining_undo(undo, updates)
    else:
        undo.append(previous)
    report.update(version=secrets.token_hex(16), can_undo=bool(undo))
    checkpoint(current, report)
    current.update(report=report, undo=undo)
