"""Bind v3 evidence to CSV identities and project only usable values into matching."""

import csv
import io
import json
import re
import secrets
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime

from backend.jackrabbit_bundle import CLASSES_FILE, PAIRINGS_FILE, STAFF_FILE, STUDENTS_FILE
from backend.jackrabbit_evidence import Evidence, require, unique
from core.roster_scope import slot_key
from core.rss_level import pack_skills


def new_import_directory(root):
    directory = root / "data" / "imports" / f"jackrabbit_{secrets.token_hex(16)}"
    if not directory.resolve().is_relative_to(root.resolve()):
        raise OSError("Invalid import directory")
    directory.mkdir(parents=True, exist_ok=False)
    return directory


@dataclass
class Staging:
    evidence: Evidence
    held: dict[str, str]
    warnings: list[str]
    # Classes without a verified time, and every original link, for the shared review.
    pending: list[dict] = field(default_factory=list)
    links: list[dict] = field(default_factory=list)
    unscheduled: set[str] = field(default_factory=set)
    # The shared workflow reviews recurring times and adjustments after parsing.
    schedule_warnings: dict[str, str] = field(default_factory=dict)

    def warn_schedule(self, cid, text):
        self.schedule_warnings[text] = cid
        self.warnings.append(text)

    @property
    def unready(self):
        """Everything that cannot enter matching without a staff decision."""
        return {**dict.fromkeys(sorted(self.unscheduled), "ambiguous or unverified schedule"), **self.held}

    def save(self, directory):
        data = self.evidence.model_dump(by_alias=True)
        data.update(held=self.unready)
        (directory / "evidence.json").write_text(json.dumps(data), encoding="utf-8")

    @property
    def summary(self):
        retry = self.evidence.retry
        return retry.summary() if retry else "Exporter retry summary unavailable."

    @property
    def support(self):
        return {s.student_id: (s.special_needs.status, s.disabilities.status) for s in self.evidence.students}

    @property
    def student_evidence(self):
        """Normalized age and skill evidence for each swimmer, without other source text."""
        found = {}
        for item in self.evidence.students:
            age = item.reported_age
            found[item.student_id] = {
                "dob": item.dob.value or "",
                "age_precision": age.precision or "",
                "age_reference_date": age.reference_date or "",
                "age_capture": "" if age.status == "captured"
                else "failed" if "failed" in (age.status, item.dob.status) else age.status,
                "rss_evidence": pack_skills(item.skills),
            }
        return found

    @property
    def import_options(self):
        """Arguments that carry the evidence into the shared student converter."""
        return dict(support=self.support, evidence=self.student_evidence)


def _identifier(value):
    require(re.fullmatch("[0-9]+", value))
    return value


def _rows(files, name):
    return list(csv.DictReader(io.StringIO(files.get(name, ""), newline="")))


def _replace(files, name, rows):
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=next(csv.reader(io.StringIO(files[name]))))
    writer.writeheader()
    writer.writerows(rows)
    files[name] = output.getvalue()


def _time(raw):
    for fmt in ("%H:%M", "%I:%M %p"):
        try:
            return datetime.strptime(raw or "", fmt).strftime("%H:%M")
        except ValueError:
            pass
    return None


def _validate_scope(evidence, files, students, classes, staff):
    scope = evidence.scope
    unique(scope.files)
    unique(scope.instructor_filter or [])
    require(set(scope.files) == set(files))
    require(sorted(item.name for item in scope.lists) == ["classes", "students"])
    unique([s.student_id for s in evidence.students])
    unique([c.class_id for c in evidence.classes])
    require(all(s.student_id in students for s in evidence.students))
    require(not evidence.classes or CLASSES_FILE in files or PAIRINGS_FILE in files)
    if CLASSES_FILE in files:
        for item in evidence.classes:
            require(item.class_id in classes and set(item.exported_instructor_ids) == classes[item.class_id])
    history = evidence.history
    require((history is not None) == (PAIRINGS_FILE in files))
    past = {}
    if history:
        unique([i.staff_id for i in history.instructors])
        unique([(c.staff_id, c.class_id) for c in history.classes])
        staff.update(i.staff_id for i in history.instructors)
        past = {f"{c.staff_id}|{c.class_id}": c for c in history.classes}
    retry = evidence.retry
    if retry is None:
        return
    kind = "bundle" if len(files) == 4 else next(iter(files)).removeprefix("jackrabbit_").removesuffix(".csv")
    require(retry.kind == kind)
    student_evidence = {s.student_id: s for s in evidence.students}
    class_evidence = {c.class_id: c for c in evidence.classes}
    require(retry.files.keys() <= files.keys())
    for item in retry.unresolved:
        key = item.record_id
        if item.record_type == "history":
            require(
                item.file == PAIRINGS_FILE
                and key in past
                and item.field == f"Past enrollment ({past[key].kind})"
            )
        elif item.record_type == "staff":
            require(item.file == PAIRINGS_FILE and key in staff and item.field == "Class history")
        elif item.record_type == "student":
            require(
                item.file == STUDENTS_FILE
                and key in students
                and item.field in ("Special Needs", "Disabilities", "DOB and Age", "Skill Level")
            )
            student = student_evidence.get(key)
            if student:
                known = {
                    "Special Needs": student.special_needs.status in ("captured", "blank"),
                    "Disabilities": student.disabilities.status in ("captured", "blank"),
                    "Skill Level": student.skills.status in ("complete", "empty"),
                    "DOB and Age": "captured" in (student.dob.status, student.reported_age.status),
                }
                require(not known[item.field])
        else:
            require(key in class_evidence or key in classes)
            require(
                (item.file == CLASSES_FILE and item.field in ("Size", "instructor_id"))
                or (item.file == PAIRINGS_FILE and item.field == "Enrollment")
            )
            record = class_evidence.get(key)
            if record:
                known = {
                    "Enrollment": record.roster.status in ("complete", "empty"),
                    "Size": record.size.value is not None,
                    "instructor_id": record.instructors.status in ("captured", "blank"),
                }
                require(not known[item.field])


def _stage_students(stage, files, students):
    records = {s.student_id: s for s in stage.evidence.students}
    for sid, row in students.items():
        item = records.get(sid)
        if item:
            require(item.special_needs.status == row["Special Needs Capture Status"])
            if any(
                date.status == "failed"
                for skill in item.skills.records
                for date in (skill.date_started, skill.date_tested, skill.date_attained)
            ):
                stage.warnings.append(f"Student {sid} — verify ambiguous or invalid skill date.")
            if item.dob.status == "failed":
                stage.warnings.append(f"Student {sid} — verify date of birth.")
            require(item.dob.original == (row["DOB"].strip() or None))
        if not item or item.skills.status != "complete":
            row["Skill Level"] = ""
        if not item or item.reported_age.status != "captured":
            row["Age"] = ""
        else:
            age = item.reported_age
            require(age.original == row["Age"].strip())
            row["Age"] = str(age.years + (age.months or 0) / 12)
    _replace(files, STUDENTS_FILE, students.values())


def _stage_classes(stage, files, rows, links):
    by_id = {c.class_id: c for c in stage.evidence.classes}
    active = defaultdict(set)
    for link in links:
        cid = _identifier(link["class_id"])
        sid = _identifier(link["swimmer_id"])
        if link["instructor_id"]:
            _identifier(link["instructor_id"])
        require(link["status"] in ("active", "archived"))
        if link["status"] == "active":
            active[cid].add(sid)
    csv_ids = {r["Class ID"] for r in rows}
    stage.links = [dict(link) for link in links]
    outside = active.keys() - csv_ids if CLASSES_FILE in files else set()
    if outside:
        count = sum(len(active.pop(cid)) for cid in outside)
        stage.warnings.append(f"{count} active enrollment links outside the exported classes. Excluded.")
    for cid in sorted(csv_ids | set(by_id) | set(active)):
        item = by_id.get(cid)
        if not item:
            stage.held[cid] = "roster not captured"
            continue
        if item.size.value not in (1, 2) and item.roster.status != "empty":
            stage.warnings.append(f"Class {cid} — purchased size unknown. No private preference.")
        if any(f.status == "failed" for f in (item.start_date, item.end_date, item.registration_opens)):
            stage.warnings.append(f"Class {cid} — verify invalid or ambiguous date.")
        if len(item.schedule.meetings) != 1 or not item.schedule.meetings[0].verified:
            stage.warn_schedule(cid, f"Class {cid} — verify ambiguous or derived schedule.")
        roster = item.roster
        if roster.status not in ("complete", "empty"):
            stage.held[cid] = f"roster {roster.status.replace('_', ' ')}"
        elif PAIRINGS_FILE in files:
            expected = set(roster.student_ids or [])
            require(expected <= active[cid])
            if active[cid] != expected:
                stage.held[cid] = "conflicting enrollment"
    ready = []
    excluded = set()
    for row in rows:
        cid = row["Class ID"]
        item = by_id.get(cid)
        if not item:
            excluded.add(cid)
            row.update(Size="", instructor_id="", Instructors="")
            stage.pending.append(row)
            continue
        schedule = item.schedule
        if row["Status"].lower() != "active":
            excluded.add(cid)
            stage.held.setdefault(cid, "verify class status")
            stage.pending.append(row)
            continue
        verified = True
        try:
            day, _, _ = slot_key(
                dict(
                    class_id=cid,
                    day_of_week=row["Days"],
                    start_time=row["Start Time"],
                    end_time=row["End Time"],
                )
            )
            if (
                schedule.days.value != [day]
                or schedule.same_time_each_day is not True
                or len(schedule.meetings) != 1
                or not schedule.meetings[0].verified
                or schedule.start_time.value != _time(row["Start Time"])
                or schedule.end_time.value != _time(row["End Time"])
            ):
                raise ValueError
        except ValueError:
            excluded.add(cid)
            stage.unscheduled.add(cid)
            verified = False
        row.update(
            {
                "Size": str(item.size.value) if item.size.value in (1, 2) else "",
                "Start Time": schedule.start_time.value or "",
                "End Time": schedule.end_time.value or "",
                "Start Date": item.start_date.value or "",
                "End Date": item.end_date.value or "",
            }
        )
        if cid in stage.held or item.instructors.status != "captured":
            if row["instructor_id"] and cid not in stage.held:
                stage.warnings.append(
                    f"Class {cid} — instructor assignment unverified. Review before matching."
                )
            row.update(instructor_id="", Instructors="")
        (ready if verified else stage.pending).append(row)
    for cid, reason in sorted(stage.unready.items()):
        text = f"Class {cid} held for review — {reason}."
        if cid in stage.held:
            stage.warnings.append(text)
        else:
            stage.warn_schedule(cid, text)
    if CLASSES_FILE in files:
        _replace(files, CLASSES_FILE, [r for r in ready if r["Class ID"] not in excluded])
    if PAIRINGS_FILE in files:
        _replace(
            files,
            PAIRINGS_FILE,
            [
                r for r in links
                if r["status"] == "archived"
                or r["class_id"] not in stage.unready.keys() | outside
            ],
        )


def stage_evidence(payload, files) -> Staging:
    """Validate before any settings or database writes. Keep raw values out of errors."""
    try:
        evidence = Evidence.model_validate(payload)
        students = _rows(files, STUDENTS_FILE)
        student_map = {_identifier(r["Student ID"]): r for r in students}
        require(len(students) == len(student_map))
        staff = [_identifier(r["Staff ID"]) for r in _rows(files, STAFF_FILE)]
        unique(staff)
        rows = _rows(files, CLASSES_FILE)
        classes: dict[str, set[str]] = defaultdict(set)
        assignments = set()
        for row in rows:
            assignment = (_identifier(row["Class ID"]), row["instructor_id"])
            require(assignment not in assignments)
            assignments.add(assignment)
            instructors = classes[row["Class ID"]]
            if row["instructor_id"]:
                instructors.add(_identifier(row["instructor_id"]))
        _validate_scope(evidence, files, student_map, classes, set(staff))
        stage = Staging(evidence, {}, [])
        if STUDENTS_FILE in files:
            _stage_students(stage, files, student_map)
        _stage_classes(stage, files, rows, _rows(files, PAIRINGS_FILE))
        return stage
    except (ValueError, TypeError, KeyError, OverflowError):
        raise ValueError("Invalid Jackrabbit evidence. Check the schema, IDs and capture counts.") from None
