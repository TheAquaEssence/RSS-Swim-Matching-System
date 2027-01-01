from __future__ import annotations

import csv
import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import server
from backend.jackrabbit_bundle import (
    CLASSES_FILE,
    PAIRINGS_FILE,
    PAST_CLASS_HEADERS,
    PAST_CLASSES_FILE,
    STAFF_FILE,
    STUDENTS_FILE,
    parse_jackrabbit_bundle,
)
from backend.tests.roster_support import (
    _complete_files, _csv_text, _post_bundle, _selected_csv, _test_services, _v2_students, _v4_files, complete_profile, make_bundle, pair_files,
)


PAST_CLASS = [
    "00101", "captured", "00199", "RSS 3 Monday", "Spring 2026", "00301 00302", "captured",
    "4/6/2026", "6/29/2026", "Class Archived", "4/6/2026", "6/29/2026", "M", "4:00pm - 4:30pm",
]


def _past(**changes):
    return list({**dict(zip(PAST_CLASS_HEADERS, PAST_CLASS, strict=True)), **changes}.values())


def test_v4_import_keeps_past_classes_exactly_and_reports_them(tmp_path):
    files = _v4_files(PAST_CLASS, _past(class_id="00198", instructor_ids="", instructor_status="failed",
                                        class_start_date=""))
    services = _test_services(tmp_path)

    response = _post_bundle(TestClient(server.create_app(services)), make_bundle(version=4, files=files))

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["past_classes"] == {
        "classes": 2, "swimmers_with_past_classes": 1, "swimmers_without_past_classes": 0,
        "swimmers_unread": 0, "swimmers_not_captured": 0,
        "classes_without_instructor_ids": 1, "classes_without_dates": 1,
    }
    assert any("no confirmed instructor ID" in warning and "00101" in warning for warning in body["warnings"])
    selected = Path(services.state.settings["last_selected_files"]["classes"])
    assert selected.with_name("past_classes.csv").read_bytes().decode() == files[PAST_CLASSES_FILE]


@pytest.mark.parametrize(("row", "key"), [
    (["00101", "failed"], "swimmers_unread"),
    (["00101", "blank"], "swimmers_without_past_classes"),
    (None, "swimmers_not_captured"),
])
def test_v4_separates_unread_and_uncaptured_swimmers_from_new_ones(row, key):
    bundle = parse_jackrabbit_bundle(make_bundle(version=4, files=_v4_files(*([row] if row else []))))

    assert bundle.past_classes[key] == 1
    assert any("Do not treat them as new" in warning for warning in bundle.warnings) == (row is None)


@pytest.mark.parametrize("rows", [
    [_past(swimmer_id="00999")],
    [_past(capture_status="unknown")],
    [_past(), ["00101", "failed"]],
    [["00101", "blank"], ["00101", "blank"]],
    [["00101", "failed", "00199"]],
    [_past(class_id="abc")],
    [_past(instructor_ids="")],
    [_past(instructor_ids="00301 00301")],
    [_past(instructor_status="blank")],
])
def test_v4_rejects_contradictory_past_classes(rows):
    with pytest.raises(ValueError, match="jackrabbit_past_classes.csv row"):
        parse_jackrabbit_bundle(make_bundle(version=4, files=_v4_files(*rows)))


@pytest.mark.parametrize(("needs", "disabilities", "expected"), [
    ("", "blank", "False"), ("", "captured", "True"), ("Use visual cues", "blank", "True"),
    ("", "failed", ""), ("", "not_captured", ""),
])
def test_v4_disabilities_status_settles_the_adapted_requirement(tmp_path, needs, disabilities, expected):
    services = _test_services(tmp_path)
    files = _v4_files(["00101", "blank"], needs=needs, disabilities=disabilities)

    response = _post_bundle(TestClient(server.create_app(services)), make_bundle(version=4, files=files))

    assert response.status_code == 200, response.text
    assert _selected_csv(services, "swimmers")[0]["has_special_needs"] == expected


def test_v4_rejects_an_unknown_disabilities_status():
    with pytest.raises(ValueError, match="invalid Disabilities capture status"):
        parse_jackrabbit_bundle(make_bundle(version=4, files=_v4_files(disabilities="Synthetic text")))


def test_past_classes_file_belongs_to_version_4_only():
    with pytest.raises(ValueError, match="unsupported filenames"):
        parse_jackrabbit_bundle(make_bundle(version=2, files=_v4_files(PAST_CLASS)))
    files = _v4_files(PAST_CLASS)
    del files[PAST_CLASSES_FILE]
    with pytest.raises(ValueError, match="exactly the 5 filenames of format version 4"):
        parse_jackrabbit_bundle(make_bundle(version=4, files=files))


def test_parse_complete_bundle_validates_metadata_headers_and_csv_escaping():
    bundle = parse_jackrabbit_bundle(make_bundle())

    assert bundle.exporter_name == "Jackrabbit Exporter"
    assert bundle.exporter_version == "1.1.0"
    assert bundle.row_counts[STUDENTS_FILE] == 1
    assert bundle.row_counts[CLASSES_FILE] == 2
    student = next(csv.DictReader(io.StringIO(bundle.files[STUDENTS_FILE], newline="")))
    assert student["Student First Name"] == "Ada, Jr."
    assert student["Notes"] == 'Line one\r\nLine "two"'


def test_header_only_pairings_and_staff_are_valid_optional_data():
    files = _complete_files()
    files[STAFF_FILE] = _csv_text(STAFF_FILE)
    files[PAIRINGS_FILE] = _csv_text(PAIRINGS_FILE)

    bundle = parse_jackrabbit_bundle(make_bundle(files=files))

    assert bundle.row_counts[STAFF_FILE] == 0
    assert bundle.row_counts[PAIRINGS_FILE] == 0
    assert any("staff payload is header-only" in warning for warning in bundle.warnings)
    assert any("pairings payload is header-only" in warning for warning in bundle.warnings)


@pytest.mark.parametrize("missing_filename", [STUDENTS_FILE, CLASSES_FILE, STAFF_FILE, PAIRINGS_FILE])
def test_files_object_requires_exactly_four_contract_keys(missing_filename):
    files = _complete_files()
    del files[missing_filename]

    with pytest.raises(ValueError, match="must contain exactly the 4 filenames"):
        parse_jackrabbit_bundle(make_bundle(files=files))


def test_students_and_classes_require_data_rows():
    files = _complete_files()
    files[STUDENTS_FILE] = _csv_text(STUDENTS_FILE)

    with pytest.raises(ValueError, match="students and classes are required"):
        parse_jackrabbit_bundle(make_bundle(files=files))


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"version": 5}, "Unsupported Jackrabbit export version"),
        ({"version": True}, "Unsupported Jackrabbit export version"),
        ({"bundle_format": "something-else"}, "Unsupported Jackrabbit export format"),
        ({"exported_at": "not-a-date"}, "ISO-8601"),
        ({"exported_at": "2026-08-12T12:00:00"}, "timezone"),
        ({"exporter": {"name": "Other", "version": "1.1.0"}}, "Unsupported exporter name"),
        (
            {"exporter": {"name": "Jackrabbit Exporter", "version": "1.0.0"}},
            "Unsupported exporter version",
        ),
    ],
)
def test_invalid_contract_metadata_is_rejected(kwargs, message):
    with pytest.raises(ValueError, match=message):
        parse_jackrabbit_bundle(make_bundle(**kwargs))


def test_locked_header_rejects_reordered_or_extra_columns():
    files = _complete_files()
    files[STAFF_FILE] = "Name,Staff ID,Status,Position,Instructor,Extra\r\nCoach,1,Active,Instructor,1,x\r\n"

    with pytest.raises(ValueError, match="header does not match format version 1"):
        parse_jackrabbit_bundle(make_bundle(files=files))


def test_desktop_import_requires_the_contract_filename(tmp_path):
    services = _test_services(tmp_path)

    response = _post_bundle(
        TestClient(server.create_app(services)),
        make_bundle(),
        filename="renamed-export.json",
    )

    assert response.status_code == 400
    assert "aqua_essence_jackrabbit_export.json" in response.json()["error"]
    assert services.state.settings["last_selected_files"]["classes"] == ""


def test_required_rows_that_all_fail_conversion_are_rejected(tmp_path):
    files = _complete_files()
    files[CLASSES_FILE] = _csv_text(
        CLASSES_FILE,
        [[
            "not-numeric", "Synthetic Class", "00301", "Synthetic Coach", "Mon",
            "04:00 PM", "04:30 PM", "Pool", "Active", "Synthetic Session",
            "9/1/2026", "12/1/2026", "RSS", "1", "2",
        ]],
    )
    services = _test_services(tmp_path)

    response = _post_bundle(TestClient(server.create_app(services)), make_bundle(files=files))

    assert response.status_code == 400
    assert "numeric Class ID" in response.json()["error"]
    assert services.state.settings["last_selected_files"]["classes"] == ""


def test_desktop_import_preserves_leading_zero_ids_quoted_newlines_and_multi_instructors(tmp_path):
    services = _test_services(tmp_path)
    response = _post_bundle(TestClient(server.create_app(services)), make_bundle())

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["instructors_added"] == 2
    assert payload["pairings_imported"] == 1
    assert payload["sessions"] == ["Spring 2026"]

    swimmers = _selected_csv(services, "swimmers")
    assert swimmers[0]["swimmer_id"] == "00101"
    assert "notes" not in swimmers[0]
    assert swimmers[0]["has_special_needs"] == ""

    classes = _selected_csv(services, "classes")
    assert [(row["class_id"], row["instructor_id"]) for row in classes] == [
        ("00201", ""),
    ]
    assert classes[0]["swimmer_1_id"] == "00101"
    assert services.repository.get_instructor("00301")["instructor_id"] == "00301"

    history = list(csv.DictReader(io.StringIO(services.repository.load_historical_pairings_csv())))
    assert history[0]["swimmer_id"] == "00101"
    assert history[0]["instructor_id"] == "00301"


def test_header_only_staff_is_supplemented_from_class_identity_without_invented_fields(tmp_path):
    files = _complete_files()
    files[CLASSES_FILE] = _csv_text(
        CLASSES_FILE,
        [[
            "00077", "Synthetic Class", "00009", "Taylor Example", "Tue",
            "05:00 PM", "05:30 PM", "Pool", "Active", "Synthetic Session",
            "1/1/2026", "2/1/2026", "RSS", "1", "2",
        ]],
    )
    files[STAFF_FILE] = _csv_text(STAFF_FILE)
    files[PAIRINGS_FILE] = _csv_text(PAIRINGS_FILE)
    services = _test_services(tmp_path)

    response = _post_bundle(TestClient(server.create_app(services)), make_bundle(files=files))

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["staff_supplemented_from_classes"] == 1
    assert payload["instructors_added"] == 1
    identity = services.repository.get_instructor("00009")
    assert identity["first_name"] == "Taylor"
    assert identity["primary_color_id"] is None
    assert identity["primary_style_id"] is None
    assert identity["can_teach_adapted"] is None
    assert any("identity fields only" in warning for warning in payload["warnings"])

    generation = TestClient(server.create_app(services)).post(
        "/api/generate",
        json={"selected_session_ids": [], "assignment_choice": "reassign"},
    )
    assert generation.status_code == 200, generation.text
    assert generation.json()['matches'] == []
    # A class can name staff for review but never adds them to the pool.
    assert generation.json()['incomplete_instructors'] == []
    assert any('00009 is not in the available pool' in w for w in generation.json()['warnings'])
    assert generation.json()['unassigned_groups'][0]['flag_codes'] == ['missing_required_information']


def test_skipped_historical_pairings_are_reported_as_warnings(tmp_path):
    files = _complete_files()
    files[PAIRINGS_FILE] = _csv_text(
        PAIRINGS_FILE,
        [["00101", "00201", "00301", "Synthetic Class", "", "archived"]],
    )
    services = _test_services(tmp_path)

    response = _post_bundle(TestClient(server.create_app(services)), make_bundle(files=files))

    assert response.status_code == 200
    payload = response.json()
    assert payload["pairings_imported"] == 0
    assert payload["pairings_skipped"] == 1
    assert any("session (term) missing: 1 (row 2 " in item for item in payload["warnings"])


def test_incomplete_optional_staff_fields_are_warnings_not_silent_defaults(tmp_path):
    files = _complete_files()
    files[STAFF_FILE] = _csv_text(STAFF_FILE, [["00301", "", "", "", ""]])
    services = _test_services(tmp_path)

    response = _post_bundle(TestClient(server.create_app(services)), make_bundle(files=files))

    assert response.status_code == 200, response.text
    payload = response.json()
    assert any("blank descriptive fields" in warning for warning in payload["warnings"])
    assert any("incomplete matcher-owned profile fields" in warning for warning in payload["warnings"])


def test_bundle_reimport_preserves_existing_curated_instructor_profile(tmp_path):
    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services))
    assert _post_bundle(client, make_bundle()).status_code == 200
    services.repository.update_instructor(
        "00301",
        {
            "primary_color_id": 4,
            "secondary_color_id": 3,
            "primary_style_id": 2,
            "secondary_style_id": 1,
            "can_teach_adapted": 1,
        },
    )

    response = _post_bundle(client, make_bundle())

    assert response.status_code == 200
    assert response.json()["instructors_added"] == 0
    instructor = services.repository.get_instructor("00301")
    assert instructor["primary_color_id"] == "4"
    assert instructor["can_teach_adapted"] == 1


@pytest.mark.parametrize('capabilities', [
    (babies, adults, adapted)
    for babies in (0, 1) for adults in (0, 1) for adapted in (0, 1)
])
def test_panel_capabilities_survive_bundle_reimport_and_database_reopen(tmp_path, capabilities):
    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services))
    assert _post_bundle(client, make_bundle()).status_code == 200
    fields = dict(zip(
        ('can_teach_babies', 'can_teach_adults', 'can_teach_adapted'), capabilities,
    ))
    profile = {
        'primary_color_id': '4', 'secondary_color_id': '3',
        'primary_style_id': '2', 'secondary_style_id': '1',
        'is_team_captain': 0, **fields,
    }
    # Exercise the same PATCH endpoint used by the instructor edit form.
    # First save the opposite values to verify that unchecked fields clear too.
    for values in ({key: 1 - value for key, value in fields.items()}, fields):
        response = client.patch('/api/instructors/00301', json={**profile, **values})
        assert response.status_code == 200, response.text
        saved = client.get('/api/instructors/00301').json()['instructor']
        assert all(saved[key] == value for key, value in values.items())

    response = _post_bundle(client, make_bundle())
    assert response.status_code == 200, response.text
    assert services.state.settings['use_db_instructors'] is True

    # Fresh application services reopen the same isolated on-disk database.
    reopened = _test_services(tmp_path)
    restored = TestClient(server.create_app(reopened)).get('/api/instructors/00301')
    assert restored.status_code == 200
    instructor = restored.json()['instructor']
    assert instructor['instructor_id'] == '00301'
    assert all(instructor[key] == value for key, value in profile.items())


@pytest.mark.parametrize("version", [1, 2, 4])
def test_completed_bundle_flows_through_solver_profiles_results_and_export(tmp_path, version):
    files = _complete_files()
    if version == 4:
        files = _v4_files(PAST_CLASS)
    elif version == 2:
        files[STUDENTS_FILE] = _v2_students("captured", "captured", needs="Use visual cues")
    else:
        student_rows = list(csv.reader(io.StringIO(files[STUDENTS_FILE], newline="")))
        student_rows[1][-1] = "Use visual cues"
        files[STUDENTS_FILE] = _csv_text(STUDENTS_FILE, student_rows[1:])

    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services))
    imported = _post_bundle(client, make_bundle(version=version, files=files))
    assert imported.status_code == 200, imported.text

    for instructor_id in ("00301", "00302"):
        services.repository.update_instructor(
            instructor_id,
            {
                "primary_color_id": 1,
                "secondary_color_id": 2,
                "primary_style_id": 1,
                "secondary_style_id": 2,
                "is_team_captain": 0,
                "can_teach_babies": 0,
                "can_teach_adults": 0,
                "can_teach_adapted": 1,
            },
        )

    generated = client.post("/api/generate", json={"selected_session_ids": [], "assignment_choice": "reassign"})

    assert generated.status_code == 200, generated.text
    assert generated.json()["ok"] is True
    assert generated.json()["matches"][0]["class_id"] == "00201"
    assert isinstance(generated.json()["matches"][0]["class_id"], str)
    job_dir = Path(services.state.last_job_dir)
    with (job_dir / "classes_filled.csv").open(encoding="utf-8", newline="") as handle:
        output_rows = list(csv.DictReader(handle))
    assert len(output_rows) == 1
    assert output_rows[0]["class_id"] == "00201"
    assert output_rows[0]["instructor_id"] in {"00301", "00302"}
    assert output_rows[0]["swimmer_1_id"] == "00101"

    profiles = json.loads((job_dir / "profiles.json").read_text(encoding="utf-8"))
    assert profiles["swimmers"]["00101"]["swimmer_id"] == "00101"
    assert profiles["instructors"]["00301"]["instructor_id"] == "00301"


@pytest.mark.parametrize(("status", "expected"), [
    ("captured", "True"), ("blank", ""), ("failed", ""), ("not_captured", ""),
])
def test_v2_needs_evidence_is_independent_of_missing_notes(tmp_path, status, expected):
    files = _complete_files()
    details = "Synthetic support\r\nrequest" if status == "captured" else ""
    files[STUDENTS_FILE] = _v2_students("failed", status, needs=details, notes="")
    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services))
    response = _post_bundle(client, make_bundle(version=2, files=files))
    assert response.status_code == 200
    assert response.json()["format_version"] == 2
    assert not any("Notes" in warning for warning in response.json()["warnings"])
    student, = _selected_csv(services, "swimmers")
    assert student["has_special_needs"] == expected
    assert student["special_needs_details"] == details


@pytest.mark.parametrize(("status", "value"), [
    ("blank", "stale"), ("failed", "stale"), ("captured", ""), ("other", ""),
])
def test_v2_rejects_invalid_capture_without_disclosing_text(status, value):
    files = _complete_files()
    files[STUDENTS_FILE] = _v2_students("captured", status, needs=value)
    with pytest.raises(ValueError, match="Special Needs capture status") as error:
        parse_jackrabbit_bundle(make_bundle(version=2, files=files))
    assert "stale" not in str(error.value)


def test_student_headers_cannot_be_relabelled_between_versions():
    with pytest.raises(ValueError, match="header does not match format version 2"):
        parse_jackrabbit_bundle(make_bundle(version=2))
    files = _complete_files()
    files[STUDENTS_FILE] = _v2_students("captured", "blank")
    with pytest.raises(ValueError, match="header does not match format version 1"):
        parse_jackrabbit_bundle(make_bundle(files=files))


def test_v2_second_swimmers_adapted_requirement_controls_fixed_pair_export(tmp_path):
    files = pair_files()
    header, first, second = csv.reader(io.StringIO(files[STUDENTS_FILE], newline=""))
    second[-1] = "Synthetic support"
    text = io.StringIO(newline="")
    writer = csv.writer(text)
    writer.writerow([*header, "Notes Capture Status", "Special Needs Capture Status"])
    writer.writerow([*first, "captured", "blank"])
    writer.writerow([*second, "captured", "captured"])
    files[STUDENTS_FILE] = text.getvalue()
    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services))
    imported = _post_bundle(client, make_bundle(version=2, files=files))
    assert imported.status_code == 200, imported.text
    assert imported.json()["roster_counts"] == {"bookings": 1, "swimmers": 2, "empty_classes": 0}
    complete_profile(client, "00301", adapted=0)
    complete_profile(client, "00302", adapted=1)
    result = client.post("/api/generate", json={"selected_session_ids": [], "assignment_choice": "reassign"})
    assert result.status_code == 200, result.text
    with (Path(services.state.last_job_dir) / "classes_filled.csv").open(encoding="utf-8", newline="") as file:
        booking, = csv.DictReader(file)
    assert booking["class_id"] == "00201"
    assert (booking["swimmer_1_id"], booking["swimmer_2_id"]) == ("00101", "00102")
    assert booking["instructor_id"] == "00302"
