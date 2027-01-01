"""Synthetic builders and request helpers shared by backend tests.

Not collected by pytest. Every builder returns fresh data, and each caller
supplies its own temporary application directory.
"""
from __future__ import annotations

import csv
import io
import json
from copy import deepcopy
from dataclasses import replace

from fastapi.testclient import TestClient

from backend import server
from backend.jackrabbit_bundle import (
    BUNDLE_FORMAT,
    CLASSES_FILE,
    FILE_HEADERS,
    PAIRINGS_FILE,
    PAST_CLASS_HEADERS,
    PAST_CLASSES_FILE,
    STAFF_FILE,
    STUDENTS_FILE,
)


def _csv_text(filename: str, rows: list[list[str]] | None = None) -> str:
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\r\n")
    writer.writerow(FILE_HEADERS[filename])
    writer.writerows(rows or [])
    return output.getvalue()


def _complete_files() -> dict[str, str]:
    return {
        STUDENTS_FILE: _csv_text(
            STUDENTS_FILE,
            [[
                "00101", "Ada, Jr.", "Example", "Example Family", "Active",
                "1/1/2018", "8 yrs, 0 mths", "RSS 4 Monday", "4",
                'Line one\r\nLine "two"', "",
            ]],
        ),
        CLASSES_FILE: _csv_text(
            CLASSES_FILE,
            [
                [
                    "00201", "RSS 4 Monday", "00301", "Grace Coach", "Mon",
                    "04:00 PM", "04:30 PM", "Pool", "Active", "Fall 2026",
                    "9/1/2026", "12/1/2026", "RSS", "1", "2",
                ],
                [
                    "00201", "RSS 4 Monday", "00302", "Robin Coach", "Mon",
                    "04:00 PM", "04:30 PM", "Pool", "Active", "Fall 2026",
                    "9/1/2026", "12/1/2026", "RSS", "1", "2",
                ],
            ],
        ),
        STAFF_FILE: _csv_text(
            STAFF_FILE,
            [
                ["00301", "Grace Coach", "Active", "Instructor", "1"],
                ["00302", "Robin Coach", "Active", "Instructor", "1"],
            ],
        ),
        PAIRINGS_FILE: _csv_text(
            PAIRINGS_FILE,
            [
                ["00101", "00199", "00301", "RSS 3 Monday", "Spring 2026", "archived"],
                ["00101", "00201", "", "RSS 4 Monday", "", "active"],
            ],
        ),
    }


def make_bundle(
    *,
    version: object = 1,
    bundle_format: str = BUNDLE_FORMAT,
    exported_at: str = "2026-08-12T12:00:00.000Z",
    exporter: dict | None = None,
    files: dict[str, str] | None = None,
) -> bytes:
    return json.dumps(
        {
            "format": bundle_format,
            "format_version": version,
            "exported_at": exported_at,
            "exporter": exporter or {"name": "Jackrabbit Exporter", "version": "1.1.0"},
            "files": _complete_files() if files is None else files,
        }
    ).encode("utf-8")


def _test_services(tmp_path):
    paths = replace(
        server.DEFAULT_BACKEND_PATHS,
        app_data_root=tmp_path,
        jobs_dir=tmp_path / "jobs",
        settings_path=tmp_path / "settings" / "user_settings.json",
        database_path=tmp_path / "data" / "aqua_essence.db",
        writable_resources_dir=tmp_path / "resources",
    )
    return server.create_application_services(
        paths=paths,
        initial_settings=deepcopy(server.make_default_settings()),
        persist_settings=False,
    )


def _post_bundle(
    client: TestClient,
    raw: bytes,
    *,
    filename: str = "aqua_essence_jackrabbit_export.json",
):
    return client.post(
        "/api/jackrabbit/import",
        files={"file": (filename, raw, "application/json")},
        data={"operator": "Synthetic Operator"},
    )


def _selected_csv(services, key: str) -> list[dict[str, str]]:
    path = services.state.settings["last_selected_files"][key]
    with open(path, encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def pair_files():
    files = _complete_files()
    rows = list(csv.reader(io.StringIO(files[STUDENTS_FILE])))[1:]
    second = list(rows[0])
    second[0] = "00102"
    second[1] = "Second Synthetic"
    files[STUDENTS_FILE] = _csv_text(STUDENTS_FILE, [*rows, second])
    files[PAIRINGS_FILE] = _csv_text(PAIRINGS_FILE, [
        ["00101", "00201", "", "Synthetic group", "", "active"],
        ["00102", "00201", "", "Synthetic group", "", "active"],
        ["00101", "00201", "00301", "Synthetic group", "", "active"],
    ])
    return files


def complete_profile(client, iid, *, adapted=1):
    response = client.patch(f'/api/instructors/{iid}', json={
        'primary_color_id': 1, 'secondary_color_id': 2,
        'primary_style_id': 1, 'secondary_style_id': 2,
        'can_teach_babies': 0, 'can_teach_adults': 0,
        'can_teach_adapted': adapted, 'is_team_captain': 0,
    })
    assert response.status_code == 200, response.text


def mixed_files(missing):
    files = pair_files()
    reader = csv.DictReader(io.StringIO(files[STUDENTS_FILE]))
    rows = list(reader)
    for row in rows:
        row['Special Needs'] = 'Use visual cues'
    if missing == 'age':
        rows[0]['Age'] = rows[0]['DOB'] = ''
    elif missing == 'name':
        rows[0]['Student First Name'] = ''
    elif missing == 'level':
        rows[0]['Skill Level'] = ''
    elif missing == 'needs':
        rows[0]['Special Needs'] = ''
    third = {**rows[1], 'Student ID': '00103', 'Current Classes': 'Synthetic individual'}
    files[STUDENTS_FILE] = _csv_text(STUDENTS_FILE, [list(r.values()) for r in [*rows, third]])
    classes = list(csv.reader(io.StringIO(files[CLASSES_FILE])))[1:]
    individual = list(classes[0])
    individual[0] = '00202'
    classes.append(individual)
    files[CLASSES_FILE] = _csv_text(CLASSES_FILE, classes)
    links = list(csv.reader(io.StringIO(files[PAIRINGS_FILE])))[1:]
    links.append(['00103', '00202', '', '', '', 'active'])
    files[PAIRINGS_FILE] = _csv_text(PAIRINGS_FILE, links)
    return files


def ready_run(tmp_path, monkeypatch):
    monkeypatch.setattr(server, 'GENERATE_RATE_LIMIT_SECONDS', 0)
    files = pair_files()
    rows = list(csv.DictReader(io.StringIO(files[CLASSES_FILE])))
    for row in rows:
        row['instructor_id'] = '00301'
        row['Instructors'] = 'Synthetic Coach'
    files[CLASSES_FILE] = _csv_text(CLASSES_FILE, [list(r.values()) for r in rows])
    students = list(csv.DictReader(io.StringIO(files[STUDENTS_FILE])))
    for row in students:
        row['Special Needs'] = 'Use visual cues'
    files[STUDENTS_FILE] = _csv_text(STUDENTS_FILE, [list(r.values()) for r in students])
    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services))
    imported = _post_bundle(client, make_bundle(files=files))
    assert imported.status_code == 200, imported.text
    complete_profile(client, '00301')
    complete_profile(client, '00302')
    return services, client, files


def _v4_files(*past_rows, disabilities="blank", needs="Use visual cues"):
    """Version 2 files plus past classes. Rows may stop early; the rest is blank."""
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(PAST_CLASS_HEADERS)
    writer.writerows([*row, *[""] * (len(PAST_CLASS_HEADERS) - len(row))] for row in past_rows)
    header, student = csv.reader(io.StringIO(
        _v2_students("captured", "captured" if needs else "blank", needs=needs), newline=""))
    students = io.StringIO(newline="")
    csv.writer(students).writerows([[*header, "Disabilities Capture Status"], [*student, disabilities]])
    return {**_complete_files(), STUDENTS_FILE: students.getvalue(),
            PAST_CLASSES_FILE: output.getvalue()}


def _v2_students(notes_status, needs_status, *, needs="", notes="Synthetic request"):
    header, student = csv.reader(io.StringIO(_complete_files()[STUDENTS_FILE], newline=""))
    student[-2:] = [notes, needs]
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow([*header, "Notes Capture Status", "Special Needs Capture Status"])
    writer.writerow([*student, notes_status, needs_status])
    return output.getvalue()
