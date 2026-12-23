"""Project a confirmed review into audience-safe rows before either renderer runs."""

import csv
import io
import re
from xml.sax.saxutils import escape

from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer

from backend.services.booking_review import expected_bookings
from backend.services.report_evidence import (
    ANALYSIS,
    RESOLUTION,
    analysis,
    missing_fields,
    resolution,
)
from backend.services.review_actions import corrected_students
from backend.services.slot_review import rows
from backend.services.weekly_matching import slot_folder
from core.roster_scope import parse_days

SCHEDULE = (
    "date",
    "weekday",
    "start",
    "review_state",
    "status",
    "booking_type",
    "swimmer_1_name",
    "swimmer_1_rss",
    "swimmer_1_age",
    "swimmer_2_name",
    "swimmer_2_rss",
    "swimmer_2_age",
    "instructor_name",
)
MANAGEMENT = (
    "class_id",
    "swimmer_1_id",
    "swimmer_2_id",
    "instructor_id",
    "lock_origin",
    "additional_swimmer_ids",
)
TITLES = {
    "assignment": "Assignment schedule",
    "analysis": "Matching analysis",
    "unassigned": "Unassigned bookings",
}


def name(row):
    return " ".join((row.get("first_name", ""), row.get("last_name", ""))).strip()


def number(value):
    return value if re.fullmatch(r"\d{1,3}(?:\.\d+)?", value or "") else ""


def booking_type(value, ids):
    kind = value.lower().replace("-", "").replace(" ", "")
    if kind == "semiprivate":
        return "Semi-private"
    if kind == "private" and len(ids) == 1:
        return "Private"
    return "Unknown"


def booked_days(slot, cid):
    """Show the days of this booking, not of every booking in its slot."""
    entry = slot.get("schedules", {}).get(cid)
    return ", ".join(entry["applied"]["days"]) if entry else slot["weekday"]


def slot_rows(root, slot, instructor, selected):
    folder = slot_folder(root, slot)
    bookings = slot.get("results", {})
    classes = {}
    students = {}
    staff = {}
    if "membership" in slot:
        for filename in (
            "classes.csv",
            "instructors.csv",
            "confirmed.csv" if "results" in slot else "swimmers.csv",
        ):
            path = folder / filename
            if path.resolve() != path.absolute():
                raise ValueError("Invalid roster path")
        classes = {r["class_id"]: r for r in rows(folder / "classes.csv")}
        students = {r["swimmer_id"]: r for r in corrected_students(folder, slot)}
        staff = {r["instructor_id"]: name(r) for r in rows(folder / "instructors.csv")}
    membership = slot.get("membership", slot.get("blocked_members", {}))
    expected = expected_bookings(slot)
    held = slot.get("held_rosters", {})
    if len(expected) != slot["bookings"]:
        raise ValueError("Incomplete roster")
    if slot.get("exported") and set(bookings) != expected:
        raise ValueError("Incomplete review")
    for cid, ids in membership.items():
        if cid not in expected or (selected is not None and cid not in selected):
            continue
        if cid in held:
            ids = held[cid]["ids"]
        entry = bookings.get(cid, {})
        invalid = cid in slot.get("invalid", {})
        iid = "" if invalid else entry.get("instructor", "")
        if instructor is not None and iid != instructor:
            continue
        state = slot.get("review_state", "Draft · Incomplete")
        status = "Assigned" if iid else "Unassigned"
        if not entry:
            status = {
                "review": "Failed",
                "blocked": "Blocked",
                "unsupported": "Unsupported",
            }.get(slot["status"], "Pending")
            state = "Draft · Incomplete"
        elif invalid or cid in held or any(i["level"] == "block" for i in entry["issues"]):
            status = "Held"
        if (
            slot.get("choices", {}).get(cid) == "keep"
            and cid in slot.get("conflicts", {})
            and not entry
        ):
            status = "Blocked"
        if slot.get("stale"):
            state = "Draft · Outdated"
        if slot["assigned_groups"] < slot["bookings"] and "Incomplete" not in state:
            state += " · Incomplete"
        row = dict(
            date=slot["date"]
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", slot["date"])
            else "",
            weekday=", ".join(parse_days(booked_days(slot, cid))) or "Unknown day",
            start=slot["start"]
            if re.fullmatch(r"\d{1,2}:\d{2}(?: ?[ap]m)?", slot["start"], re.I)
            else "Unknown time",
            additional_swimmer_ids=", ".join(ids[2:]),
            review_state=state,
            status=status,
            class_id=cid,
            instructor_id=iid,
            instructor_name=staff[iid] if iid else "",
            lock_origin=entry.get("lock", "") if iid else "",
            booking_type=booking_type(
                classes.get(cid, {}).get("booking_type", ""), ids
            ),
        )
        for n, sid in enumerate(ids[:2], 1):
            student = students.get(sid, {})
            prefix = f"swimmer_{n}_"
            row[prefix + "id"] = sid
            row[prefix + "name"] = name(student)
            row[prefix + "rss"] = number(student.get("skill_level"))
            row[prefix + "age"] = number(student.get("age"))
        yield row, entry


def project(root, slots, kind, instructor=None, grouped=False, scope=None):
    if instructor is not None and (kind != "assignment" or not instructor):
        raise ValueError("Individual schedules require one instructor")
    fields = SCHEDULE if instructor is not None else SCHEDULE + MANAGEMENT
    if kind in ("unassigned", "analysis"):
        fields += RESOLUTION
    if kind == "analysis":
        fields += ANALYSIS
    if kind == "slot":
        fields += ("match_type", "match_reason")
    records = []
    for slot in sorted(slots, key=lambda s: (s["date"], s["start"], s["index"])):
        selected = scope[slot["index"]] if scope else None
        for row, entry in slot_rows(root, slot, instructor, selected):
            if kind == "unassigned" and row["instructor_id"]:
                continue
            if kind in ("unassigned", "analysis"):
                resolution(row, slot, entry)
            if kind == "analysis":
                analysis(row, slot, entry)
            if kind == "slot":
                row["match_type"] = entry["origin"] if row["instructor_id"] else ""
                row["match_reason"] = missing_fields(entry) or row["status"]
            records.append(row)
    if grouped:
        records.sort(
            key=lambda r: (
                not r["instructor_id"],
                r["instructor_name"].casefold(),
                r["instructor_id"],
            )
        )
    return fields, [{key: str(row.get(key, "")) for key in fields} for row in records]


def csv_bytes(fields, records):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(fields)
    for row in records:
        writer.writerow(
            "'" + v if v.lstrip().startswith(("=", "+", "-", "@")) else v
            for v in row.values()
        )
    return output.getvalue().encode("utf-8")


def pdf_bytes(kind, records, grouped):
    output = io.BytesIO()
    styles = getSampleStyleSheet()
    title = TITLES[kind]
    doc = SimpleDocTemplate(
        output,
        title=title,
        leftMargin=36,
        rightMargin=36,
        topMargin=36,
        bottomMargin=40,
    )
    story = [
        Paragraph(title, styles["Title"]),
        Paragraph(
            "1 booking" if len(records) == 1 else f"{len(records)} bookings",
            styles["Normal"],
        ),
    ]
    previous = None
    for row in records:
        when = " ".join(row[k] for k in ("date", "weekday", "start"))
        teacher = row["instructor_name"]
        if row.get("instructor_id"):
            teacher += " (" + row["instructor_id"] + ")"
        heading = (teacher or "Without an instructor") if grouped else when
        if heading != previous:
            story.append(Paragraph(escape(heading), styles["Heading2"]))
            previous = heading
        label = [
            when if grouped else teacher,
            row.get("class_id"),
            row["booking_type"],
            row["status"],
            row["review_state"],
            row.get("lock_origin"),
        ]
        block = [Paragraph(escape(" · ".join(filter(None, label))), styles["Heading4"])]
        for n in (1, 2):
            key = f"swimmer_{n}_"
            swimmer = row[key + "name"]
            if row.get(key + "id"):
                swimmer += " (" + row[key + "id"] + ")"
            if swimmer:
                line = f"{swimmer} · RSS {row[key + 'rss'] or 'unknown'} · Age {row[key + 'age'] or 'unknown'}"
                block.append(Paragraph(escape(line), styles["Normal"]))
        if row.get("additional_swimmer_ids"):
            block.append(
                Paragraph(
                    escape("Additional members · " + row["additional_swimmer_ids"]),
                    styles["Normal"],
                )
            )
        for key, value in row.items():
            if key not in SCHEDULE + MANAGEMENT and value:
                block.append(
                    Paragraph(
                        escape(key.replace("_", " ").capitalize() + " · " + value),
                        styles["Normal"],
                    )
                )
        story.append(KeepTogether([*block, Spacer(1, 8)]))

    def footer(canvas, document):
        canvas.saveState()
        canvas.setFont("Helvetica", 9)
        canvas.drawString(36, 22, title)
        canvas.drawRightString(document.pagesize[0] - 36, 22, f"Page {document.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return output.getvalue()
