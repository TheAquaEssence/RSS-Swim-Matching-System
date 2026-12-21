"""Check a synthetic fixed-roster job against its source, including the printed tables."""

import argparse
import base64
from collections import Counter
import csv
import json
from pathlib import Path
import re
import zlib

from core.roster_scope import validate_single_slot
from solvers.python_cpsat.engine.notes_parser import parse_notes


def _check(condition, message):
    if not condition:
        raise ValueError(message)


def _index(rows, key):
    indexed = {}
    for row in rows:
        value = row.get(key)
        _check(
            isinstance(value, str) and value.strip() and value not in indexed,
            f"Missing or duplicate {key}",
        )
        indexed[value] = row
    return indexed


def _read(path, key):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, strict=True)
        fields = reader.fieldnames or []
        _check(key in fields and len(fields) == len(set(fields)), f"Invalid header in {path.name}")
        return _index(reader, key)


def _members(row):
    first, second = row["swimmer_1_id"], row["swimmer_2_id"]
    return (first, second) if second else (first,)


def _name(person):
    return f"{person['first_name']} {person['last_name']}"


def validate_source(root, classes="classes.csv"):
    _check(classes in ("classes.csv", "keep.csv", "unsafe.csv"), "Unknown synthetic roster")
    bookings = _read(root / classes, "class_id")
    swimmers = _read(root / "swimmers.csv", "swimmer_id")
    pool = _read(root / "instructors.csv", "instructor_id")
    _check(
        bookings and pool and pool.keys() == _read(root / "available.csv", "instructor_id").keys(),
        "Missing roster or inconsistent availability",
    )
    validate_single_slot(bookings.values())
    members = [sid for row in bookings.values() for sid in _members(row)]
    _check(Counter(members) == Counter(swimmers.keys()), "Missing or repeated swimmer membership")
    for cid, row in bookings.items():
        if classes == "classes.csv":
            _check(row["instructor_id"] == "", "Expected a blank starting assignment")
        group = _members(row)
        for sid in group:
            s = swimmers[sid]
            _check(_name(s) == f"S{sid} C{cid}", "Unexpected synthetic swimmer label")
            _check(s["has_special_needs"] in ("0", "1", ""), "Invalid needs status")
            if s["age"]:
                _check(0 <= float(s["age"]) <= 100, "Invalid age")
            if s["skill_level"]:
                _check(1 <= int(s["skill_level"]) <= 12, "Invalid level")
        if len(group) == 2:
            first, second = (swimmers[sid] for sid in group)
            for field, limit in (("age", 2), ("skill_level", 1)):
                if first[field] and second[field]:
                    _check(
                        abs(float(first[field]) - float(second[field])) <= limit,
                        f"Invalid pair {cid} exceeds {field} limit",
                    )
    return bookings, swimmers, pool


def _check_assignment(swimmer, coach):
    _check(
        all(swimmer[key] for key in ("age", "skill_level", "has_special_needs")),
        "Assigned incomplete swimmer",
    )
    age = float(swimmer["age"])
    for needed, field in (
        (age < 2.5, "can_teach_babies"),
        (age >= 18, "can_teach_adults"),
        (swimmer["has_special_needs"] == "1", "can_teach_adapted"),
    ):
        _check(not needed or coach[field] == "1", f"Missing qualification {field}")
    requests = parse_notes(swimmer["notes"])
    excluded = {name.casefold() for name in requests["avoid"] + requests["never"]}
    _check(_name(coach).casefold() not in excluded, "Excluded instructor")


def _pdf_cells(path):
    # Only the pinned ReportLab writer's small ASCII85 + Flate streams and
    # literal-string text operators are supported. Fail closed on layout changes.
    limit = 2_000_000
    with path.open("rb") as handle:
        pdf = handle.read(limit + 1)
    _check(
        len(pdf) <= limit and pdf.startswith(b"%PDF-") and pdf.rstrip().endswith(b"%%EOF"),
        "Invalid synthetic PDF",
    )
    cells = []
    for stream in re.findall(rb"\bstream\r?\n(.*?)endstream", pdf, re.S):
        inflater = zlib.decompressobj()
        try:
            page = inflater.decompress(base64.a85decode(stream, adobe=True), limit + 1)
        except (ValueError, zlib.error) as exc:
            raise ValueError("Unreadable report stream") from exc
        limit -= len(page)
        _check(limit >= 0 and inflater.eof, "Invalid report stream length")
        cells.extend(
            re.sub(r"\\([()\\])", r"\1", item.decode("latin1"))
            for item in re.findall(rb"\(((?:[^()\\]|\\.)*)\) Tj", page)
        )
    return cells


def _check_pdf(path, assigned, unassigned, classes):
    cells = _pdf_cells(path)
    for label, count in (
        ("Total Classes", classes),
        ("Unassigned Swimmers", len(unassigned)),
        ("Assigned Swimmers", sum(len(group) for _, group, _ in assigned)),
    ):
        _check(cells[cells.index(label) + 1] == str(count), f"Wrong PDF count for {label}")

    # Ignore repeated names in the separate Review Items section. Require the
    # instructor, entire swimmer cell and match type to occur together, in order.
    start = cells.index("Match Assignments") + 1
    end = cells.index("Unassigned Swimmers", start) if unassigned else len(cells)
    table = cells[start:end]
    expected = Counter((coach, ", ".join(group), kind) for coach, group, kind in assigned)
    printed = Counter(
        tuple(table[i : i + 3]) for i, cell in enumerate(table) if cell.startswith("Coach ")
    )
    _check(printed == expected, "PDF assignment rows differ")
    labels = Counter(cell for cell in table if re.match(r"S\d", cell))
    _check(labels == Counter(row[1] for row in expected), "PDF assigned swimmer cells differ")
    review = cells[end:]
    _check(
        Counter(cell for cell in review if re.match(r"S\d", cell)) == Counter(unassigned.keys()),
        "PDF unassigned swimmer rows differ",
    )
    positions = [i for i, cell in enumerate(review) if cell in unassigned]
    for start, stop in zip(positions, positions[1:] + [len(review)]):
        label = review[start]
        _check(_printed_in_order(review[start + 1 : stop], unassigned[label]), f"PDF reason differs for {label}")


def _printed_in_order(cells, text):
    """Find text as wrapped lines that a page break may interleave with other cells."""
    for begin, first in enumerate(cells):
        if not first or not text.startswith(first):
            continue
        remaining = text[len(first):].lstrip()
        for line in cells[begin + 1 :]:
            if not remaining:
                break
            if line and remaining.startswith(line):
                remaining = remaining[len(line):].lstrip()
        if not remaining:
            return True
    return False


def reconcile(root: Path, job: Path, *, classes="classes.csv", payload=None):
    """Raise on any discrepancy. Only read explicit source and job paths."""
    bookings, swimmers, pool = validate_source(root, classes)
    if payload is None:
        payload = json.loads((job / "result.json").read_text(encoding="utf-8"))
    _check(payload["ok"] is True, "Unsuccessful job")
    matches = _index(payload["matches"], "class_id")
    waiting = _index(payload["unassigned"], "swimmer_id")
    groups = _index(payload["unassigned_groups"], "class_id")
    history = _read(root / "historical_pairings.csv", "swimmer_id")
    filled = _read(job / "classes_filled.csv", "class_id")
    _check(matches.keys() <= bookings.keys() == filled.keys(), "Unexpected or missing class")
    _check(groups.keys() == bookings.keys() - matches.keys(), "Missing or unexpected unassigned group")
    _index(payload["matches"], "instructor_id")  # Each instructor has capacity for one booking.
    assigned, unassigned = [], {}
    for cid, booking in bookings.items():
        row = filled[cid]
        group = _members(booking)
        _check(
            all(
                row[k] == booking[k]
                for k in ("day_of_week", "start_time", "end_time", "swimmer_1_id", "swimmer_2_id")
            ),
            f"CSV changed booking {cid}",
        )
        if cid not in matches:
            _check(
                not row["instructor_id"] and not row["instructor_name"] and not row["match_type"],
                "CSV staffed waiting group",
            )
            diagnostic = groups[cid]
            _check(tuple(diagnostic["ids"]) == group, "Unassigned group changed")
            reason = diagnostic["reason"]
            _check(
                row["match_reason"] == reason
                and row.get("match_reason_code") == diagnostic.get("reason_code"),
                f"CSV reason differs for {cid}",
            )
            for sid in group:
                _check(
                    sid in waiting
                    and waiting[sid].get("class_id") == cid
                    and not waiting[sid].get("instructor_id")
                    and waiting[sid]["swimmer_name"] == _name(swimmers[sid])
                    and waiting[sid]["reason"] == reason
                    and all(waiting[sid].get(key) == diagnostic.get(key) for key in ("reason_code", "reason_details")),
                    f"Missing or misplaced unassigned swimmer {sid}",
                )
                unassigned[_name(swimmers[sid])] = reason
            continue
        match = matches[cid]
        iid = match["instructor_id"]
        _check(
            iid in pool and iid == row["instructor_id"] and row["match_type"] == match["match_type"],
            f"Assignment disagreement for {cid}",
        )
        _check(
            match["instructor_name"] == row["instructor_name"] == _name(pool[iid]),
            "Instructor label mismatch",
        )
        if match["match_type"] == "continuity":
            _check(
                any(history.get(sid, {}).get("instructor_id") == iid for sid in group),
                "Continuity differs from supplied history",
            )
        elif match["match_type"] == "pre-assigned":
            _check(iid == booking["instructor_id"], "Kept instructor differs from source")
        else:
            _check(match["match_type"] == "compatibility", "Unexpected match type")
        if len(group) == 2:
            _check(match["type"] == "pair" and _members(match) == group, "JSON pair changed")
        else:
            _check(
                match["type"] == "individual" and match["swimmer_id"] == group[0],
                "JSON individual changed",
            )
        for number, sid in enumerate(group, start=1):
            key = f"swimmer_{number}_name" if len(group) == 2 else "swimmer_name"
            _check(
                match[key] == row[f"swimmer_{number}_name"] == _name(swimmers[sid]),
                "Swimmer label mismatch",
            )
            _check_assignment(swimmers[sid], pool[iid])
        assigned.append(
            (_name(pool[iid]), tuple(_name(swimmers[s]) for s in group), match["match_type"])
        )

    _check(len(waiting) == len(unassigned), "Unexpected unassigned swimmer")
    summary = payload["summary"]
    _check(
        summary["classes"] == len(bookings)
        and summary["unassigned_swimmers"] == len(waiting)
        and summary["assigned_swimmers"] == len(swimmers) - len(waiting),
        "Wrong JSON totals",
    )
    _check_pdf(job / "matching_report.pdf", assigned, unassigned, len(bookings))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("job", type=Path)
    parser.add_argument(
        "--classes", choices=["classes.csv", "keep.csv", "unsafe.csv"], default="classes.csv"
    )
    args = parser.parse_args()
    reconcile(args.inputs, args.job, classes=args.classes)
    print("Synthetic roster reconciled with result JSON, filled CSV and PDF tables.")
