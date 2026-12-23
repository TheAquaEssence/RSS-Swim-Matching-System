"""Synthetic v3 handoff, including the disabled exporter's agreed example."""

import csv
import hashlib
import json
from copy import deepcopy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import server
from backend.jackrabbit_bundle import (
    CLASSES_FILE,
    PAIRINGS_FILE,
    SIDECAR_FORMAT,
    STAFF_FILE,
    STUDENTS_FILE,
    parse_jackrabbit_bundle,
)
from backend.tests.roster_support import (
    _post_bundle,
    _selected_csv,
    _test_services,
    complete_profile,
)


def example():
    return json.loads((Path(__file__).parent / "fixtures/jackrabbit-v3.json").read_text())


def active():
    data = example()
    files = data["files"]
    classes = data["evidence"]["classes"]
    files[CLASSES_FILE] = files[CLASSES_FILE].splitlines()[0] + (
        "\n000201,RSS 3,000301,Synthetic Coach,Mon,4:00 PM,4:30 PM,Pool,Active,Term A,09/01/2026,12/18/2026,RSS,1,2"
        "\n000202,RSS 5,,,Mon,4:00 PM,4:30 PM,Pool,Active,Term A,09/01/2026,12/18/2026,RSS,1,2"
    )
    files[STAFF_FILE] = files[STAFF_FILE].replace("000301,,,", "000301,Synthetic Coach,Active,")
    schedule = classes[0]["schedule"]
    schedule["days"].update(value=["Monday"], original="Mon")
    schedule.update(
        same_time_each_day=True,
        meetings=[dict(weekday="Monday", start_time="16:00", end_time="16:30", verified=True)],
    )
    classes[1]["schedule"] = deepcopy(schedule)
    return data


def encode(data):
    return json.dumps(data).encode()


def test_exporter_example_stages_for_review_without_selecting_an_invented_slot(tmp_path):
    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services))
    before = deepcopy(services.state.settings)
    response = _post_bundle(client, encode(example()))
    assert response.status_code == 200, response.text
    assert response.json()["review_only"]
    assert services.state.settings == before
    (path,) = tmp_path.glob("data/imports/*/evidence.json")
    staged = json.loads(path.read_text())
    student = staged["students"][0]
    assert student["student_id"] == "000101"
    assert student["reported_age"]["months"] == 11
    assert student["reported_age"]["reference_date"] is None
    assert student["skills"]["records"][1]["date_started"]["value"] == "2026-11-02"
    assert staged["classes"][1]["schedule"]["start_time"]["value"] == "20:30"
    assert staged["classes"][1]["size"]["value"] is None
    assert staged["held"]["000202"] == "roster failed"
    assert "Synthetic" not in response.text


@pytest.mark.parametrize("version", ["1.1.0", "1.1.12", "1.99.0"])
def test_compatible_releases(version):
    data = example()
    data["exporter"]["version"] = version
    assert parse_jackrabbit_bundle(encode(data)).exporter_version == version


@pytest.mark.parametrize("version", ["1.0.99", "2.0.0", "1.1.0-rc", "1.01.0", "1.1", 1.1])
def test_version_bounds(version):
    data = example()
    data["exporter"]["version"] = version
    with pytest.raises(ValueError, match="Unsupported exporter version"):
        parse_jackrabbit_bundle(encode(data))


@pytest.mark.parametrize(
    "damage",
    [
        lambda e: e["students"].append(e["students"][0]),
        lambda e: e["classes"].append(e["classes"][0]),
        lambda e: e["students"][0].update(student_id=101),
        lambda e: e["students"][0].update(student_id="101"),
        lambda e: e["classes"][0]["roster"].update(student_ids=["101"]),
        lambda e: e["classes"][1]["roster"].update(student_ids=[]),
        lambda e: e["students"][0]["disabilities"].update(text="private sentinel"),
        lambda e: e["students"][0]["special_needs"].update(status="private sentinel"),
        lambda e: e["students"][0]["skills"]["records"][0].update(skill_record_id="000902"),
        lambda e: e["classes"][0]["schedule"]["start_time"].update(value="4:00 PM"),
        lambda e: e["classes"][0]["size"].update(csv_value_origin="derived_from_class_name"),
        lambda e: e["retry"]["totals"].update(recovered=1),
        lambda e: e["retry"]["unresolved"].append(e["retry"]["unresolved"][0]),
        lambda e: e["retry"]["unresolved"][0].update(field="private sentinel"),
        lambda e: e.pop("scope"),
    ],
)
def test_invalid_before_selection(tmp_path, damage):
    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services))
    before = deepcopy(services.state.settings)
    data = active()
    damage(data["evidence"])
    response = _post_bundle(client, encode(data))
    assert response.status_code == 400
    assert "private sentinel" not in response.text
    assert services.state.settings == before
    assert not list(tmp_path.glob("data/imports/*"))
    assert services.repository.count_instructors() == 0


@pytest.mark.parametrize(
    "status,expected", [("captured", "True"), ("blank", "False"), ("failed", ""), ("not_captured", "")]
)
def test_independent_support_and_held_roster(tmp_path, status, expected):
    data = active()
    data["evidence"]["students"][0]["disabilities"]["status"] = status
    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services))
    response = _post_bundle(client, encode(data))
    assert response.status_code == 200, response.text
    assert response.json()["roster_counts"] == dict(bookings=1, swimmers=1, empty_classes=0, held_classes=1)
    first, held = _selected_csv(services, "classes")
    assert first["swimmer_1_id"] == "000101"
    assert held["roster_review"] == "roster failed" and not held["size"]
    assert _selected_csv(services, "swimmers")[0]["has_special_needs"] == expected
    if status != "failed":
        return
    assert "Data capture failed" in response.text
    complete_profile(client, "000301", adapted=0)
    params = {"selected_session_ids": [], "assignment_choice": "keep"}
    assert client.post("/api/generate", json=params).status_code == 400
    params["assignment_choice"] = "reassign"
    services.state.last_generate_started_at = 0
    assert not client.post("/api/generate", json=params).json()["matches"]
    complete_profile(client, "000301", adapted=1)
    services.state.last_generate_started_at = 0
    result = client.post("/api/generate", json=params).json()
    assert [m["class_id"] for m in result["matches"]] == ["000201"]
    job = Path(services.state.last_job_dir)
    assert json.loads((job / "profiles.json").read_text())["swimmers"]["000101"]["has_special_needs"] is None
    with (job / "classes_filled.csv").open() as handle:
        assert [r["class_id"] for r in csv.DictReader(handle)] == ["000201", "000202"]


def companion(data, name, raw):
    sidecar = deepcopy(data)
    del sidecar["files"]
    sidecar.update(format=SIDECAR_FORMAT, csv=dict(name=name, sha256=hashlib.sha256(raw).hexdigest()))
    e = sidecar["evidence"]
    e["scope"]["files"] = [name]
    if name != STUDENTS_FILE:
        e["students"] = []
    if name not in (CLASSES_FILE, PAIRINGS_FILE):
        e["classes"] = []
    if name != PAIRINGS_FILE:
        e["history"] = None
    e["retry"] = None
    return sidecar


@pytest.mark.parametrize(
    "name,purpose",
    [
        (STUDENTS_FILE, "swimmers"),
        (CLASSES_FILE, "classes"),
        (STAFF_FILE, "instructors"),
        (PAIRINGS_FILE, "historical_pairings"),
    ],
)
def test_picker_binds_exact_bytes_and_snapshots(tmp_path, name, purpose):
    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services))
    data = active()
    path = tmp_path / name
    raw = data["files"][name].replace("\n", "\r\n").encode("utf-8-sig")
    path.write_bytes(raw)
    body = dict(purpose=purpose, selected_path=str(path), require_evidence=True)
    assert client.post("/api/pick_file", json=body).status_code == 400
    metadata = path.with_name(name + ".evidence.json")
    metadata.write_bytes(encode(companion(data, name, raw)))
    response = client.post("/api/pick_file", json=body)
    assert response.status_code == 200, response.text
    selected = Path(services.state.settings["last_selected_files"][purpose])
    assert selected != path and selected.with_name("evidence.json").exists()
    if purpose == "swimmers":
        assert _selected_csv(services, purpose)[0]["has_special_needs"] == "True"
    path.write_bytes(raw.replace(b"\r\n", b"\n"))
    body["require_evidence"] = False
    assert client.post("/api/pick_file", json=body).status_code == 400
    assert services.state.settings["last_selected_files"][purpose] == str(selected)


def test_grouped_retry_followed_by_clean_export(tmp_path):
    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services))
    data = active()
    name = STUDENTS_FILE
    raw = (data["files"][name] + "\n000103,Synthetic,Third,,Active,,6,,,,,blank,blank").encode()
    path = tmp_path / name
    path.write_bytes(raw)
    payload = companion(data, name, raw)
    e = payload["evidence"]
    first, second = e["students"]
    third = deepcopy(second)
    third["student_id"] = "000103"
    third["special_needs"]["status"] = "blank"
    e["students"].append(third)
    for student in (second, third):
        student["skills"].update(status="empty", records_expected=0, reason="")
    counts = dict(records=3, eligible=5, attempted=5, recovered=4, unresolved=1)
    retry = e["retry"] = dict(
        kind="students",
        outcome="complete",
        started_at=payload["exported_at"],
        totals=counts,
        files={name: counts},
        records_without_id=0,
        unresolved=[
            dict(
                file=name,
                record_type="student",
                record_id="000102",
                field="Special Needs",
                category="missing_field",
            )
        ],
    )
    body = dict(purpose="swimmers", selected_path=str(path))
    metadata = path.with_name(name + ".evidence.json")
    metadata.write_bytes(encode(payload))
    response = client.post("/api/pick_file", json=body)
    assert response.status_code == 200, response.text
    summary = response.json()["retry_summary"]
    assert "3 affected records, 5 distinct failures, 4 recovered, 1 unresolved" in summary
    assert summary.count("000102 — Special Needs") == 1
    assert "Synthetic" not in summary
    old = services.state.settings["last_selected_files"]["swimmers"]
    assert _selected_csv(services, "swimmers")[1]["support_evidence"].startswith("special_needs:failed")
    # Duplicated failure keys cannot inflate the one reconciled summary.
    retry["unresolved"] *= 2
    counts.update(eligible=6, attempted=6, unresolved=2)
    metadata.write_bytes(encode(payload))
    assert client.post("/api/pick_file", json=body).status_code == 400
    assert services.state.settings["last_selected_files"]["swimmers"] == old
    raw = raw.replace(b"blank,failed", b"blank,blank")
    path.write_bytes(raw)
    payload["csv"]["sha256"] = hashlib.sha256(raw).hexdigest()
    second["special_needs"]["status"] = "blank"
    first["disabilities"]["status"] = "blank"
    counts.update(records=0, eligible=0, attempted=0, recovered=0, unresolved=0)
    retry.update(files={}, outcome="not_needed", unresolved=[])
    metadata.write_bytes(encode(payload))
    clean = client.post("/api/pick_file", json=body).json()
    assert "0 distinct failures" in clean["retry_summary"] and "000102" not in clean["retry_summary"]
    assert all(row["has_special_needs"] == "False" for row in _selected_csv(services, "swimmers"))
    assert services.state.settings["last_selected_files"]["swimmers"] != old


def test_missing_evidence_and_extra_links_cannot_be_used_as_complete():
    data = active()
    data["evidence"]["students"].clear()
    data["files"][PAIRINGS_FILE] += "\n000102,000201,,,Term A,active"
    bundle = parse_jackrabbit_bundle(encode(data))
    assert bundle.staging.held["000201"] == "conflicting enrollment"
    assert "active" not in bundle.files[PAIRINGS_FILE]
    assert "RSS 3" not in bundle.files[STUDENTS_FILE]


def test_weekly_selection_keeps_the_same_evidence_boundary(tmp_path):
    from backend.tests.test_slot_selection import preview

    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services))
    data = active()
    data["evidence"]["classes"][1]["start_date"] = data["evidence"]["classes"][0]["start_date"]
    data["evidence"]["classes"][1]["end_date"] = data["evidence"]["classes"][0]["end_date"]
    _, slots = preview(client, encode(data))
    report = client.get("/api/weekly").json()
    assert sum(w.startswith("Exporter retry") for w in report["warnings"]) == 1
    assert slots[0]["membership"] == {"000201": ["000101"], "000202": []}
    assert any("roster failed" in w for w in report["warnings"])
    assert not any("missing active enrollment" in w for w in slots[0]["messages"])
    assert (services.paths.jobs_dir / report["id"] / "evidence.json").is_file()


def test_size_failure_and_recovery_never_use_the_ratio_as_a_purchase():
    data = active()
    e = data["evidence"]
    size = e["classes"][0]["size"]
    size.update(status="blank", original=None, value=None, csv_value_origin="derived_from_class_name")
    retry = e["retry"]
    retry["files"][CLASSES_FILE] = dict(records=1, eligible=1, attempted=1, recovered=0, unresolved=1)
    retry["totals"].update(records=3, eligible=4, attempted=4, unresolved=4)
    retry["unresolved"].append(
        dict(
            file=CLASSES_FILE, record_type="class", record_id="000201", field="Size", category="missing_value"
        )
    )
    staged = parse_jackrabbit_bundle(encode(data))
    assert "000201 — Size" in staged.staging.summary
    assert next(csv.DictReader(staged.files[CLASSES_FILE].splitlines()))["Size"] == ""
    size.update(status="captured", original="2", value=2, csv_value_origin="class_list")
    with pytest.raises(ValueError, match="evidence"):
        parse_jackrabbit_bundle(encode(data))
    retry["unresolved"].pop()
    retry["files"][CLASSES_FILE].update(recovered=1, unresolved=0)
    retry["totals"].update(recovered=1, unresolved=3)
    recovered = parse_jackrabbit_bundle(encode(data))
    assert next(csv.DictReader(recovered.files[CLASSES_FILE].splitlines()))["Size"] == "2"


def test_ambiguous_classes_companion_leaves_selection_unchanged(tmp_path):
    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services))
    data = example()
    path = tmp_path / CLASSES_FILE
    path.write_text(data["files"][CLASSES_FILE], encoding="utf-8")
    metadata = path.with_name(path.name + ".evidence.json")
    metadata.write_bytes(encode(companion(data, CLASSES_FILE, path.read_bytes())))
    before = deepcopy(services.state.settings)
    response = client.post("/api/pick_file", json=dict(purpose="classes", selected_path=str(path)))
    assert response.json()["review_only"]
    assert services.state.settings == before
    assert any("roster failed" in w for w in response.json()["warnings"])


@pytest.mark.parametrize("expected,accepted", [(0, True), (None, False), (1, False)])
def test_verified_empty_count_in_bundle_and_student_companion(expected, accepted):
    from backend.jackrabbit_bundle import parse_jackrabbit_sidecar

    data = active()
    data["evidence"]["retry"] = None
    data["evidence"]["students"][1]["skills"].update(
        status="empty", records_expected=expected, pages_read=0, records=[], reason="")
    raw = data["files"][STUDENTS_FILE].encode()
    metadata = encode(companion(data, STUDENTS_FILE, raw))
    for read in (lambda: parse_jackrabbit_bundle(encode(data)),
                 lambda: parse_jackrabbit_sidecar(STUDENTS_FILE, raw, metadata)):
        if accepted:
            skills = read().staging.evidence.students[1].skills
            assert skills.status == "empty" and skills.records_expected == 0
        else:
            with pytest.raises(ValueError):
                read()


def test_v3_can_omit_skill_histories_entirely():
    data = active()
    data["evidence"]["retry"] = None
    for student in data["evidence"]["students"]:
        student.pop("skills")
    staged = parse_jackrabbit_bundle(encode(data)).staging
    assert all(student.skills.status == "not_captured" for student in staged.evidence.students)


@pytest.mark.parametrize("standalone", [False, True])
def test_program_conflict_preserves_selection_and_review_reason(tmp_path, standalone):
    from backend.tests.test_booking_scope import v3

    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services))
    before = deepcopy(services.state.settings)
    data = json.loads(v3([dict(category="Water Fitness", name="RSS Saturday")]))
    if standalone:
        path = tmp_path / CLASSES_FILE
        path.write_bytes(data["files"][CLASSES_FILE].encode())
        path.with_name(path.name + ".evidence.json").write_bytes(
            encode(companion(data, CLASSES_FILE, path.read_bytes())))
        result = client.post("/api/pick_file", json=dict(purpose="classes", selected_path=str(path))).json()
    else:
        result = _post_bundle(client, encode(data)).json()
        assert result["held_classes"] == 1
    assert result["review_only"]
    assert any("CAT 1 disagrees" in warning for warning in result["warnings"])
    assert services.state.settings == before
    (saved,) = tmp_path.glob("data/imports/*/evidence.json")
    assert "CAT 1 disagrees" in json.loads(saved.read_text())["held"]["000201"]
