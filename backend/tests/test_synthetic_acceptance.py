"""Source-app acceptance using only freshly generated synthetic inputs."""

import csv
from dataclasses import replace
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import db, server
from backend.history_reduction import UNDATED, reduce_database_history
from backend.services.repository import SqliteRepository
from core.reference_snapshot import REFERENCE_KEYS
from data_generation.acceptance_fixtures import UNASSIGNED_CASES, generate
from data_generation.reconcile_fixed_roster import reconcile
from frontend.xai_dashboard.data_manager import DataManager
from solvers.python_cpsat.engine.data_loader import DataLoader


@pytest.fixture
def inputs(tmp_path, monkeypatch, request):
    # The SQLite repository selects its database process-wide.
    monkeypatch.setattr(db, "_db_path", None)
    root = tmp_path / "synthetic"
    generate(root, seed=11, unassigned_case=getattr(request, "param", None))
    return root


def _rows(path):
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _write_rows(path, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def _snapshot(root):
    return {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}


def _app(inputs, *, saved=False, classes="classes.csv"):
    scratch = inputs.parent / "app"
    paths = replace(
        server.DEFAULT_BACKEND_PATHS,
        app_data_root=scratch,
        jobs_dir=scratch / "jobs",
        database_path=inputs / "profiles.db" if saved else scratch / "empty.db",
        settings_path=scratch / "settings.json",
        writable_resources_dir=scratch / "resources",
    )
    files = {key: str(server.APP_ROOT / "data/source" / f"{key}.csv") for key in REFERENCE_KEYS}
    files.update(
        classes=str(inputs / classes),
        swimmers=str(inputs / "swimmers.csv"),
        instructors=str(inputs / ("available.csv" if saved else "instructors.csv")),
        historical_pairings=str(inputs / "historical_pairings.csv"),
    )
    settings = server.make_default_settings()
    settings.update(last_selected_files=files, use_db_instructors=saved)
    services = server.create_application_services(
        paths=paths, initial_settings=settings, persist_settings=False
    )
    return TestClient(server.create_app(services)), services


def _run(inputs, *, saved=False, classes="classes.csv", choice=None):
    before = _snapshot(inputs)
    client, services = _app(inputs, saved=saved, classes=classes)
    response = client.post("/api/generate", json={"assignment_choice": choice} if choice else {})
    assert response.status_code == 200, response.text
    job = Path(services.state.last_job_dir)
    result = response.json()
    reconcile(inputs, job, classes=classes)
    reconcile(inputs, job, classes=classes, payload=result)
    assert _snapshot(inputs) == before
    return job, {m["class_id"]: m for m in result["matches"]}, result["unassigned"]


def test_padded_and_unpadded_ids_stay_distinct_in_one_run(inputs):
    classes = "keep.csv"
    bookings = {row["class_id"]: row for row in _rows(inputs / classes)}
    swimmers = {row["swimmer_id"]: row for row in _rows(inputs / "swimmers.csv")}
    instructors = {row["instructor_id"]: row for row in _rows(inputs / "instructors.csv")}
    _write_rows(inputs / classes, [
        dict(bookings["001"], swimmer_1_id="1", instructor_id="001"),
        dict(bookings["004"], class_id="1", swimmer_1_id="001"),
    ])
    _write_rows(inputs / "swimmers.csv", [
        dict(swimmers["0101"], swimmer_id="1", first_name="S1"),
        dict(swimmers["0102"], notes="prefer Coach I001"),
        dict(swimmers["0106"], swimmer_id="001", first_name="S001", last_name="C1", has_special_needs="1", notes=""),
    ])
    _write_rows(inputs / "instructors.csv", [
        dict(instructors["0201"], instructor_id="001", last_name="I001"),
        dict(instructors["0204"], instructor_id="1", last_name="I1", can_teach_adapted="1"),
        instructors["0203"],
    ])
    _write_rows(inputs / "available.csv", [{"instructor_id": iid} for iid in ("001", "1", "0203")])
    _write_rows(inputs / "historical_pairings.csv", [
        dict(swimmer_id="001", instructor_id="0203", session="Synthetic 1", num_sessions=2),
    ])

    loader = DataLoader.from_files(
        inputs / classes, inputs / "swimmers.csv", inputs / "instructors.csv",
        inputs / "historical_pairings.csv", server.APP_ROOT / "data/source",
    )
    for lookup, id_field in (
        (loader.classes.get, "class_id"),
        (loader.get_swimmer, "swimmer_id"),
        (loader.get_instructor, "instructor_id"),
    ):
        assert getattr(lookup("001"), id_field) == "001"
        assert getattr(lookup("1"), id_field) == "1"
        assert lookup(1) is lookup("1")
    for lookup, padded in ((loader.get_swimmer, "0102"), (loader.get_instructor, "0203")):
        assert lookup(padded) is not None
        assert lookup(int(padded)) is None

    job, matches, unassigned = _run(inputs, classes=classes, choice="keep")
    assert not unassigned
    assert {cid: (m["instructor_id"], m["match_type"]) for cid, m in matches.items()} == {
        "001": ("001", "pre-assigned"),
        "1": ("1", "compatibility"),
    }
    blocked = "continuity_blocked_by_adapted_capability"
    assert blocked in matches["1"]["flag_codes"]
    assert blocked not in matches["001"]["flag_codes"]
    assert {
        (row["class_id"], row["swimmer_1_id"], row["swimmer_2_id"], row["instructor_id"])
        for row in _rows(job / "classes_filled.csv")
    } == {("001", "1", "0102", "001"), ("1", "001", "", "1")}

    dashboard = DataManager(str(job))
    for lookup, id_field in (
        (dashboard.get_swimmer, "swimmer_id"),
        (dashboard.get_instructor, "instructor_id"),
    ):
        assert lookup("001")[id_field] == "001"
        assert lookup("1")[id_field] == "1"
        assert lookup(1) is lookup("1")
    for lookup, padded in ((dashboard.get_swimmer, "0102"), (dashboard.get_instructor, "0203")):
        assert lookup(padded) is not None
        assert lookup(int(padded)) is None

    client, _ = _app(inputs, classes=classes)
    for idx, match in enumerate(dashboard.matches):
        current = match["instructor_id"]
        response = client.get(f"/xai/api/match/{idx}/alternatives")
        assert response.status_code == 200, response.text
        comparisons = response.json()
        assert comparisons["current"]["instructor_id"] == current
        alternatives = {row["instructor_id"]: row for row in comparisons["alternatives"]}
        assert set(alternatives) == {"001", "1", "0203"} - {current}
        other = "1" if current == "001" else "001"
        assert "instructor already assigned to another group" in alternatives[other]["blocked_by"]


def test_fixed_bookings_survive_partial_generation(inputs):
    bookings = _rows(inputs / "classes.csv")
    assert len(bookings) == 8
    assert all(row["instructor_id"] == "" for row in bookings)
    job, matches, unassigned = _run(inputs)
    assert {cid: (m["instructor_id"], m["match_type"]) for cid, m in matches.items()} == {
        "001": ("0201", "compatibility"),
        "002": ("0202", "continuity"),
        "003": ("0203", "continuity"),
        "004": ("0204", "compatibility"),
    }
    assert "continuity_blocked_by_adapted_capability" in matches["001"]["flag_codes"]
    assert "non_response_swimmer_type" in matches["003"]["flag_codes"]
    # Counts without dates protect nobody, so losing this backup is not a dispute.
    assert "insufficient_teaching_history" in matches["004"]["flag_codes"]
    assert "continuity_capacity_conflict" not in matches["004"]["flag_codes"]
    review = {r["swimmer_id"]: r for r in unassigned}
    assert set(review) == {"0107", "0108", "0109", "0110", "0111", "0112"}
    assert "missing_required_information" in review["0109"]["flag_codes"]
    assert "first_name" in review["0109"]["reason"]
    # Unknown age needs baby and adult staff. Unknown adapted needs restrict staff without a hold.
    assert {review[sid]["reason_code"] for sid in ("0107", "0108")} == {"qualification_failure"}
    assert review["0110"]["reason_code"] == "capacity_shortage"
    assert all(review[sid]["reason_code"] == "capacity_shortage" for sid in ("0111", "0112"))

    # Independently corrupt each artifact. Merely counting rows cannot detect swaps.
    payload = json.loads((job / "result.json").read_text(encoding="utf-8"))
    assert {group["class_id"] for group in payload["unassigned_groups"]} == {"005", "006", "007", "008"}
    groups = [group for group in payload["unassigned_groups"] if group["class_id"] != "008"]
    with pytest.raises(ValueError, match="unassigned group"):
        reconcile(inputs, job, payload={**payload, "unassigned_groups": groups})
    capacity_row = next(row for row in payload["unassigned"] if row["swimmer_id"] == "0112")
    assert capacity_row.pop("class_id") == "008"
    with pytest.raises(ValueError, match="unassigned swimmer"):
        reconcile(inputs, job, payload=payload)
    capacity_row["class_id"] = "008"
    payload["unassigned"][0] = payload["unassigned"][1]
    with pytest.raises(ValueError):
        reconcile(inputs, job, payload=payload)

    # Keep the original inputs untouched and challenge the same real job with
    # alternate qualifications for either member.
    alternate = inputs.parent / "alternate"
    generate(alternate)
    for filename, key, identity, field, value, error in (
        ("instructors.csv", "instructor_id", "0201", "can_teach_babies", "0", "qualification"),
        ("instructors.csv", "instructor_id", "0201", "can_teach_adapted", "0", "qualification"),
        ("instructors.csv", "instructor_id", "0202", "can_teach_adults", "0", "qualification"),
    ):
        rows = _rows(inputs / filename)
        next(row for row in rows if row[key] == identity)[field] = value
        path = alternate / filename
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=rows[0])
            writer.writeheader()
            writer.writerows(rows)
        with pytest.raises(ValueError, match=error):
            reconcile(alternate, job)
        path.write_bytes((inputs / filename).read_bytes())

    filled = job / "classes_filled.csv"
    original = filled.read_bytes()
    filled.write_bytes(original.replace(b"0112", b"0111"))
    with pytest.raises(ValueError):
        reconcile(inputs, job)
    filled.write_bytes(original)
    pdf = job / "matching_report.pdf"
    pdf.write_bytes(pdf.read_bytes()[:100])
    with pytest.raises(ValueError):
        reconcile(inputs, job)


@pytest.mark.parametrize(
    ("inputs", "expected"),
    [(None, "capacity_shortage"), *((case, case) for case in UNASSIGNED_CASES)],
    indirect=["inputs"],
)
def test_unassigned_booking_reason_survives_exports_and_restart(inputs, expected):
    job, _, unassigned = _run(inputs)
    saved = json.loads((job / "result.json").read_text(encoding="utf-8"))
    booking = next(group for group in saved["unassigned_groups"] if group["class_id"] == "008")
    assert booking["reason_code"] == expected
    assert booking["ids"] == ["0111", "0112"]

    client, _ = _app(inputs)
    recovered = client.get("/api/latest_generation_result").json()
    assert recovered["has_result"] is True
    assert recovered["unassigned_groups"] == saved["unassigned_groups"]
    for row in recovered["unassigned"]:
        original = next(item for item in unassigned if item["swimmer_id"] == row["swimmer_id"])
        for key in ("class_id", "reason", "reason_code", "reason_details"):
            assert row[key] == original[key]


def test_explainability_tracks_latest_result_across_restart(inputs):
    client, _ = _app(inputs)
    assert client.get("/api/latest_generation_result").json()["has_result"] is False
    assert client.get("/xai/api/overview").json()["has_result"] is False

    job, _, _ = _run(inputs)
    before = _snapshot(job)
    recovered, _ = _app(inputs)
    latest = recovered.get("/api/latest_generation_result").json()
    overview = recovered.get("/xai/api/overview").json()
    assert latest["has_result"] is overview["has_result"] is True
    assert overview["summary"] == latest["summary"]
    matches = recovered.get("/xai/api/matches").json()["matches"]
    assert matches == latest["matches"]
    idx = next(i for i, match in enumerate(matches) if match["class_id"] == "001")
    detail = recovered.get(f"/xai/api/match/{idx}").json()["breakdown"]
    comparisons = recovered.get(f"/xai/api/match/{idx}/alternatives").json()
    tuned = recovered.post("/xai/api/what-if/tune", json={}).json()["results"]
    pair = next(row for row in tuned if row["swimmer_ids"] == ["0101", "0102"])
    assert detail["aggregation"] == "harmonic_mean"
    assert detail["score"] == comparisons["current"]["score"] == pair["tuned_score"]
    scenario = recovered.post(
        "/xai/api/what-if/relax", json={"swimmer_id": "0102", "constraint": "adapted"}
    ).json()
    occupied = next(row for row in scenario["affected_instructors"] if row["instructor_id"] == "0204")
    assert "instructor already assigned to another group" in occupied["remaining_blockers"]
    assert occupied["eligible"] is False
    assert _snapshot(job) == before


def test_unassigned_diagnosis_preserves_proposal_and_export_membership(inputs, monkeypatch):
    from solvers.python_cpsat import solver_wrapper

    job, matches, unassigned = _run(inputs)
    monkeypatch.setattr(solver_wrapper, "install_uncaught_exception_logging", lambda *_: None)
    monkeypatch.setattr(server, "run_solver", lambda _, request, result:
                        solver_wrapper.main([str(request), str(result)]))
    monkeypatch.setattr(solver_wrapper, "diagnose_fixed_booking",
                        lambda *args, **kwargs: {"reason": "", "flag_codes": []})
    client, services = _app(inputs)
    without_diagnosis = client.post("/api/generate", json={}).json()
    assert without_diagnosis["matches"] == list(matches.values())
    assert {"individual", "pair"} == {m["type"] for m in matches.values()}
    assert [(s["class_id"], s["swimmer_id"]) for s in unassigned] == [
        (s["class_id"], s["swimmer_id"]) for s in without_diagnosis["unassigned"]
    ]
    rows = _rows(job / "classes_filled.csv")
    baseline = _rows(Path(services.state.last_job_dir) / "classes_filled.csv")
    membership = ("class_id", "swimmer_1_id", "swimmer_2_id", "instructor_id")
    assert [tuple(row[key] for key in membership) for row in rows] == [
        tuple(row[key] for key in membership) for row in baseline
    ]


def test_saved_pool_and_counted_history(inputs):
    repository = SqliteRepository(inputs / "profiles.db")
    assert repository.count_instructors() == 5
    rows, details = _rows(inputs / "historical_pairings.csv"), {}
    claims, reviews = reduce_database_history(repository.load_historical_pairings_csv(), details=details)
    assert len(claims.splitlines()) == 1 and set(reviews.values()) == {UNDATED}
    assert {(sid, iid, past["counts"]["reported"]) for sid, facts in details.items()
            for iid, past in facts["backups"].items()} == {
        (r["swimmer_id"], r["instructor_id"], int(r["num_sessions"])) for r in rows}
    counts = {r["swimmer_id"]: r["num_sessions"] for r in rows}
    assert counts["0105"] == "4" and counts["0106"] == "1"
    job, matches, _ = _run(inputs, saved=True)
    assert {r["instructor_id"] for r in _rows(job / "instructors_db.csv")} == {
        "0201",
        "0202",
        "0203",
        "0204",
    }
    assert matches["003"]["instructor_id"] == "0203"
    assert matches["003"]["match_type"] == "continuity"
    assert len(matches) == 4


def test_keep_and_reassign_check_second_member(inputs, monkeypatch):
    assigned = _rows(inputs / "keep.csv")
    assert [r["instructor_id"] for r in assigned if r["instructor_id"]] == ["0201"]
    monkeypatch.setattr(server, "GENERATE_RATE_LIMIT_SECONDS", 0)
    client, _ = _app(inputs, classes="unsafe.csv")
    assert client.post("/api/generate", json={}).status_code == 409
    rejected = client.post("/api/generate", json={"assignment_choice": "keep"})
    assert rejected.status_code == 400
    assert "qualification" in rejected.json()["error"]
    kept_job, kept, _ = _run(inputs, classes="keep.csv", choice="keep")
    assert kept["001"]["match_type"] == "pre-assigned"
    assert kept["001"]["instructor_id"] == "0201"
    new_job, reassigned, _ = _run(inputs, classes="unsafe.csv", choice="reassign")
    assert reassigned["001"]["match_type"] == "compatibility"
    assert reassigned["001"]["instructor_id"] == "0201"

    # Same names and totals, but a different printed match type for the pair.
    (new_job / "matching_report.pdf").write_bytes((kept_job / "matching_report.pdf").read_bytes())
    with pytest.raises(ValueError, match="PDF assignment"):
        reconcile(inputs, new_job, classes="unsafe.csv")
