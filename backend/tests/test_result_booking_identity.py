"""Results carry each booking's supplied class ID and slot, including after a restart."""

import csv
from dataclasses import replace
from pathlib import Path

from fastapi.testclient import TestClient

from backend import db, server
from core.reference_snapshot import REFERENCE_KEYS
from data_generation.acceptance_fixtures import generate

SLOT = ("day_of_week", "start_time", "end_time")


def _rows(path):
    with path.open(encoding="utf-8", newline="") as handle:
        return {row["class_id"]: row for row in csv.DictReader(handle)}


def _members(item):
    keys = ("swimmer_1_id", "swimmer_2_id") if item.get("type") == "pair" else ("swimmer_id",)
    return {item[key] for key in keys}


def test_results_match_supplied_class_slot_and_members(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "_db_path", None)
    inputs = tmp_path / "synthetic"
    generate(inputs)
    app_data = tmp_path / "app"
    paths = replace(
        server.DEFAULT_BACKEND_PATHS,
        app_data_root=app_data,
        jobs_dir=app_data / "jobs",
        database_path=app_data / "data.db",
        settings_path=app_data / "settings.json",
        writable_resources_dir=app_data / "resources",
    )
    files = {key: str(server.APP_ROOT / "data/source" / f"{key}.csv") for key in REFERENCE_KEYS}
    for key in ("classes", "swimmers", "instructors"):
        files[key] = str(inputs / f"{key}.csv")

    def start():
        settings = server.make_default_settings()
        settings.update(last_selected_files=files, use_db_instructors=False)
        services = server.create_application_services(
            paths=paths, initial_settings=settings, persist_settings=False
        )
        return TestClient(server.create_app(services)), services

    client, services = start()
    generated = client.post("/api/generate", json={})
    assert generated.status_code == 200, generated.text
    exported = _rows(Path(services.state.last_job_dir) / "classes_filled.csv")

    restarted, _ = start()
    recovered = restarted.get("/api/latest_generation_result").json()
    assert recovered["has_result"] is True

    bookings = _rows(inputs / "classes.csv")
    for result in (generated.json(), recovered):
        assert {item["type"] for item in result["matches"]} == {"individual", "pair"}
        shown = {}
        for item in [*result["matches"], *result["unassigned"]]:
            booking = bookings[item["class_id"]]
            assert [item[key] for key in SLOT] == [booking[key] for key in SLOT]
            assert [exported[item["class_id"]][key] for key in SLOT] == [booking[key] for key in SLOT]
            shown.setdefault(item["class_id"], set()).update(_members(item))
        assert shown == {
            cid: {row[key] for key in ("swimmer_1_id", "swimmer_2_id") if row[key]}
            for cid, row in bookings.items()
        }
