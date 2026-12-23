"""Project a confirmed review into audience-safe rows before either renderer runs."""

import csv
import io
import re
from functools import lru_cache
from xml.sax.saxutils import escape

from reportlab.lib.styles import getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table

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
from core import age
from core.resource_paths import resolve_resource_root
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

OUTCOMES = {
    "draft": "Draft",
    "incomplete": "Finalized · Incomplete",
    "finalized": "Finalized",
}


def name(row):
    return " ".join((row.get("first_name", ""), row.get("last_name", ""))).strip()


def number(value):
    return value if re.fullmatch(r"\d{1,3}(?:\.\d+)?", value or "") else ""


def shown_age(student, booking):
    """Use the age that Review shows: from the birth date on the first lesson, otherwise as recorded."""
    facts = age.assess(student, booking)
    if facts.source != "dob":
        return number(student.get("age"))
    months = int(facts.shown * 12 + 0.07)
    # Staff qualifications change at two and a half, so young children keep a decimal.
    return str(months // 12) if months >= 36 or months % 12 == 0 else f"{months * 10 // 12 / 10}"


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
        blocked = any(i["level"] == "block" for i in entry.get("issues", ()))
        if instructor is not None and (iid != instructor or cid in held or blocked):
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
        elif invalid or cid in held or blocked:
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
        if instructor is not None:
            # Open bookings elsewhere in the slot are not this instructor's business.
            state = state.replace(" · Incomplete", "")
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
            row[prefix + "age"] = shown_age(student, classes.get(cid, {}))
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


def outcome(records):
    """Say whether a report is a draft, or final with bookings still open."""
    states = [row["review_state"] for row in records]
    if not all(state.startswith("Finalized") for state in states):
        return "draft"
    return "incomplete" if any("Incomplete" in state for state in states) else "finalized"


def summary(records):
    """Count the same rows that the files contain."""
    counts = dict(bookings=len(records), assigned=0, unassigned=0, held=0, unmatched=0)
    for row in records:
        counts[{"Assigned": "assigned", "Unassigned": "unassigned", "Held": "held"}.get(row["status"], "unmatched")] += 1
    counts["draft"] = sum(not row["review_state"].startswith("Finalized") for row in records)
    return counts


def heading(row, grouped):
    """Name the section of a row. Files and the preview use the same one."""
    if not grouped:
        return " ".join(row[k] for k in ("date", "weekday", "start"))
    teacher = row["instructor_name"]
    if row.get("instructor_id"):
        teacher += " (" + row["instructor_id"] + ")"
    return teacher or "Without an instructor"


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


@lru_cache(maxsize=1)
def _unicode_font():
    path = resolve_resource_root() / "backend/fonts/NotoSansSC-Regular.ttf"
    font = TTFont("NotoSansSC", str(path))
    pdfmetrics.registerFont(font)
    return font.fontName


def _paragraph(text, style):
    # Keep the existing layout for Western text. Use a single embedded font
    # for mixed-script lines so a copied name stays together.
    if any(ord(char) > 255 for char in text):
        style = style.clone(style.name + "Unicode", fontName=_unicode_font())
    return Paragraph(escape(text), style)


def pdf_bytes(kind, records, grouped, person=""):
    output = io.BytesIO()
    styles = getSampleStyleSheet()
    title = TITLES[kind] + (" for " + person if person else "")
    state = OUTCOMES[outcome(records)] if records else ""
    doc = SimpleDocTemplate(
        output,
        title=title,
        leftMargin=36,
        rightMargin=36,
        topMargin=36,
        bottomMargin=40,
    )
    story = [
        _paragraph(title, styles["Title"]),
        Paragraph(
            "1 booking" if len(records) == 1 else f"{len(records)} bookings",
            styles["Normal"],
        ),
        *([Paragraph(state, styles["Normal"])] if state else []),
        Spacer(1, 8),
    ]
    sections: list[tuple[str, list]] = []
    for row in records:
        when = " ".join(row[k] for k in ("date", "weekday", "start"))
        teacher = row["instructor_name"]
        if row.get("instructor_id"):
            teacher += " (" + row["instructor_id"] + ")"
        section = heading(row, grouped)
        if not sections or sections[-1][0] != section:
            sections.append((section, []))
        label = [
            when if grouped else teacher,
            row.get("class_id"),
            "Type unknown" if row["booking_type"] == "Unknown" else row["booking_type"],
            row["status"],
            row["review_state"],
            row.get("lock_origin"),
        ]
        block = [_paragraph(" · ".join(filter(None, label)), styles["Heading4"])]
        for n in (1, 2):
            key = f"swimmer_{n}_"
            swimmer = row[key + "name"]
            if row.get(key + "id"):
                swimmer += " (" + row[key + "id"] + ")"
            if swimmer:
                line = f"{swimmer} · Age {row[key + 'age'] or 'unknown'}"
                block.append(_paragraph(line, styles["Normal"]))
        if row.get("additional_swimmer_ids"):
            block.append(
                _paragraph(
                    "Additional members · " + row["additional_swimmer_ids"],
                    styles["Normal"],
                )
            )
        for key, value in row.items():
            if key not in SCHEDULE + MANAGEMENT and value:
                block.append(
                    _paragraph(
                        key.replace("_", " ").capitalize() + " · " + value,
                        styles["Normal"],
                    )
                )
        sections[-1][1].append([block])
    # The page frame has its own 6-point padding on both sides.
    width = doc.width - 12
    for section, blocks in sections:
        # The heading row repeats on every page. A booking moves whole unless it is longer than a page.
        story.append(Table(
            [[_paragraph(section, styles["Heading2"])], *blocks],
            colWidths=[width], repeatRows=1, splitInRow=1,
            style=[("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                   ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                   ("VALIGN", (0, 0), (-1, -1), "TOP")],
        ))

    def footer(canvas, document):
        canvas.saveState()
        canvas.setFont("Helvetica", 9)
        # Each printed page says what it is, also when it is read alone.
        canvas.drawString(36, 22, TITLES[kind] + (" · " + state if state else ""))
        canvas.drawRightString(document.pagesize[0] - 36, 22, f"Page {document.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return output.getvalue()
