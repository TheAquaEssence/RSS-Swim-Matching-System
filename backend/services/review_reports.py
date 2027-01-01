"""Project a confirmed review into audience-safe rows before either renderer runs."""

import csv
import io
import re
from datetime import date
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import HRFlowable, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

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
    "swimmer_1_age",
    "swimmer_2_name",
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


def swimmer_names(root, slots):
    """Names of the booked swimmers, so staff do not have to recognize Student IDs."""
    found = {}
    for slot in slots:
        folder = slot_folder(root, slot)
        path = folder / ("confirmed.csv" if "results" in slot else "swimmers.csv")
        if "membership" not in slot or not path.is_file():
            continue
        ids = {sid for members in slot["membership"].values() for sid in members}
        for row in corrected_students(folder, slot):
            if row["swimmer_id"] in ids and name(row):
                found[row["swimmer_id"]] = name(row)
    return found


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


INK = colors.HexColor("#1f3a5f")
MUTED = colors.HexColor("#556070")
RULE = colors.HexColor("#d5d9e0")
COLUMNS = (146, 176, 100, 106)


def pdf_styles():
    def style(key, size, color=colors.black, font="Helvetica", before=0, after=0):
        return ParagraphStyle(key, fontName=font, fontSize=size, leading=size * 1.3, textColor=color,
                              spaceBefore=before, spaceAfter=after)

    return {
        "title": style("title", 19, INK, "Helvetica-Bold", after=2),
        "count": style("count", 9.5, MUTED, after=6),
        "group": style("group", 12, INK, "Helvetica-Bold", before=12, after=5),
        "column": style("column", 8, MUTED, "Helvetica-Bold"),
        "strong": style("strong", 10, font="Helvetica-Bold"),
        "body": style("body", 10),
        "small": style("small", 8.5, MUTED),
    }


def when_text(row):
    """Name the day and time first. The date is the first lesson of the slot."""
    day = row["weekday"] + " " + row["start"]
    if not row["date"]:
        return day
    first = date.fromisoformat(row["date"])
    return f"{day} · {first:%B} {first.day}, {first.year}"


def pdf_bytes(kind, records, grouped):
    output = io.BytesIO()
    styles = pdf_styles()
    title = TITLES[kind]
    doc = SimpleDocTemplate(
        output,
        title=title,
        author="Aqua Essence",
        pagesize=LETTER,
        leftMargin=36,
        rightMargin=36,
        topMargin=36,
        bottomMargin=44,
    )

    def text(value, style):
        return Paragraph(escape(value), styles[style])

    def line(cells, *rules):
        table = Table([cells], colWidths=COLUMNS)
        table.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            *rules,
        ]))
        return table

    under = ("LINEBELOW", (0, 0), (-1, -1), 0.5, RULE)
    story = [
        text(title, "title"),
        text("1 booking" if len(records) == 1 else f"{len(records)} bookings", "count"),
    ]
    previous = None
    for row in records:
        when = when_text(row)
        teacher = [text(row["instructor_name"] or "Without an instructor", "strong")]
        if row.get("instructor_id"):
            teacher.append(text("ID " + row["instructor_id"], "small"))
        swimmers = []
        for n in (1, 2):
            key = f"swimmer_{n}_"
            swimmer, sid = row[key + "name"], row.get(key + "id")
            if swimmer or sid:
                swimmers.append(text(swimmer or "Name unavailable", "body"))
                age = re.sub(r"\.0+$", "", row[key + "age"]) or "unknown"
                swimmers.append(text(f"Age {age}" + (f" · ID {sid}" if sid else ""), "small"))
        if row.get("additional_swimmer_ids"):
            swimmers.append(text("Additional members · " + row["additional_swimmer_ids"], "small"))
        lesson = [text(row["booking_type"], "body")]
        if row.get("class_id"):
            lesson.append(text("Booking " + row["class_id"], "small"))
        status = [text(row["status"], "body"), text(row["review_state"], "small")]
        if row.get("lock_origin"):
            status.append(text(row["lock_origin"], "small"))
        details = [
            text(key.replace("_", " ").capitalize() + " · " + value, "small")
            for key, value in row.items()
            if key not in SCHEDULE + MANAGEMENT and value
        ]
        block = [line([text(when, "strong") if grouped else teacher, swimmers, lesson, status],
                      *(() if details else (under,)))]
        if details:
            block += [*details, Spacer(1, 5), HRFlowable(width="100%", thickness=0.5, color=RULE, spaceAfter=0)]
        # Two instructors can share a name, so the group heading keeps the ID.
        group = (row.get("instructor_id", ""), row["instructor_name"]) if grouped else when
        if group != previous:
            heading = (row["instructor_name"] or "Without an instructor") if grouped else when
            if grouped and row.get("instructor_id"):
                heading += " · ID " + row["instructor_id"]
            names = ("When" if grouped else "Instructor", "Swimmers", "Lesson", "Status")
            block = [text(heading, "group"), line([text(label, "column") for label in names], under), *block]
            previous = group
        story.append(KeepTogether(block))

    def footer(canvas, document):
        canvas.saveState()
        canvas.setFont("Helvetica", 8.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(36, 24, "Aqua Essence · " + title)
        canvas.drawRightString(document.pagesize[0] - 36, 24, f"Page {document.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return output.getvalue()
