"""Snapshot a selected CSV and its adjacent v3 evidence before changing selection."""

import csv
import io
import shutil

from backend.csv_import import import_classes, import_instructors, import_students
from backend.history_reduction import enrollment_rows, history_csv, link_problems
from backend.jackrabbit_bundle import (
    CLASSES_FILE,
    FILE_HEADERS,
    MAX_BUNDLE_BYTES,
    PAIRINGS_FILE,
    STAFF_FILE,
    STUDENTS_FILE,
    parse_jackrabbit_sidecar,
)
from backend.jackrabbit_roster import build_fixed_roster
from backend.jackrabbit_staging import new_import_directory

PURPOSES = {
    CLASSES_FILE: "classes",
    STUDENTS_FILE: "swimmers",
    STAFF_FILE: "instructors",
    PAIRINGS_FILE: "historical_pairings",
}


def _convert(name, text, stage):
    if name == STUDENTS_FILE:
        return import_students(text, verified_capture_statuses=True, **stage.import_options)
    if name == STAFF_FILE:
        return import_instructors(text)
    if name == PAIRINGS_FILE:
        return history_csv(enrollment_rows(text)), [
            "Only archived enrollment links are used for this history input.",
            *link_problems(enumerate(stage.links, 2))[1],
        ]
    classes, warnings = import_classes(text, held=stage.held)
    if not next(csv.DictReader(io.StringIO(classes)), None):
        return None, [*warnings, "No verified class slot. The selected files are unchanged."]
    # A classes companion contains the verified member IDs even without a pairings CSV.
    links = io.StringIO(newline="")
    writer = csv.DictWriter(links, fieldnames=FILE_HEADERS[PAIRINGS_FILE])
    writer.writeheader()
    for item in stage.evidence.classes:
        if item.class_id not in stage.unready:
            for sid in item.roster.student_ids or []:
                writer.writerow(dict(class_id=item.class_id, swimmer_id=sid, status="active"))
    roster = build_fixed_roster(classes, links.getvalue(), held=stage.unready)
    return roster.classes_csv, warnings + roster.warnings


def stage_companion(path, purpose, root, required):
    companion = path.with_name(path.name + ".evidence.json")
    if not companion.exists():
        if required:
            raise ValueError("Missing .evidence.json companion. Keep it beside the original CSV.")
        return None
    if PURPOSES.get(path.name) != purpose:
        raise ValueError("Choose the original Jackrabbit CSV for this input.")
    with path.open("rb") as source, companion.open("rb") as metadata:
        bundle = parse_jackrabbit_sidecar(
            path.name, source.read(MAX_BUNDLE_BYTES + 1), metadata.read(MAX_BUNDLE_BYTES + 1)
        )
    stage = bundle.staging
    text, warnings = _convert(path.name, bundle.files[path.name], stage)
    stage.warnings.extend(warnings)
    directory = new_import_directory(root)
    try:
        stage.save(directory)
        if text is None:
            return None, stage
        selected = directory / f"{purpose}.csv"
        selected.write_text(text, encoding="utf-8", newline="")
        return selected, stage
    except Exception:
        shutil.rmtree(directory, ignore_errors=True)
        raise
