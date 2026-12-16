"""Only synthetic copies are changed once a job has captured its inputs."""

import hashlib
import json
from pathlib import Path

import pytest

from backend import server
from backend.tests.test_synthetic_acceptance import _app
from data_generation.acceptance_fixtures import generate


@pytest.mark.parametrize("saved", [False, True])
def test_worker_uses_captured_inputs(tmp_path, monkeypatch, saved):
    root = tmp_path / "inputs"
    generate(root)
    client, services = _app(root, saved=saved)
    files = services.state.settings["last_selected_files"]
    custom = tmp_path / "colors.csv"
    custom.write_bytes(Path(files["personality_colors"]).read_bytes())
    files["personality_colors"] = str(custom)
    original = server.run_solver

    def change_inputs(exe, request, result):
        for key in (
            "classes",
            "swimmers",
            "instructors",
            "historical_pairings",
            "personality_colors",
        ):
            Path(files[key]).rename(tmp_path / key)
        original(exe, request, result)

    monkeypatch.setattr(server, "run_solver", change_inputs)
    result = client.post("/api/generate", json={"history_source": "csv"})
    assert result.status_code == 200, result.text
    assert len(result.json()["matches"]) == 4
    job = Path(services.state.last_job_dir)
    manifest = json.loads((job / "inputs/manifest.json").read_text())
    for item in manifest["files"].values():
        assert (
            hashlib.sha256((job / item["snapshot"]).read_bytes()).hexdigest()
            == item["sha256"]
        )
    assert (job / "profiles.json").is_file()
    assert (job / "reference_inputs/personality_colors.csv").read_bytes() == (
        tmp_path / "personality_colors"
    ).read_bytes()
    assert client.get("/api/latest_generation_result").json()["has_result"]


def test_changed_swimmers_invalidate_assignment_review(tmp_path, monkeypatch):
    root = tmp_path / "inputs"
    generate(root)
    client, _ = _app(root, classes="keep.csv")
    monkeypatch.setattr(server, "GENERATE_RATE_LIMIT_SECONDS", 0)
    first = client.post("/api/generate", json={})
    assert first.status_code == 409
    path = root / "swimmers.csv"
    path.write_text(path.read_text().replace("visual cues", "visual prompts"))
    second = client.post(
        "/api/generate",
        json={
            "assignment_choice": "keep",
            "assignment_fingerprint": first.json()["assignment_fingerprint"],
        },
    )
    assert second.status_code == 409
    assert (
        second.json()["assignment_fingerprint"]
        != first.json()["assignment_fingerprint"]
    )


def test_snapshot_failure_leaves_previous_result_selected(tmp_path, monkeypatch):
    from backend.services import input_snapshot
    from unittest.mock import Mock

    root = tmp_path / "inputs"
    generate(root)
    client, services = _app(root)
    worker = Mock()
    monkeypatch.setattr(server, "run_solver", worker)
    monkeypatch.setattr(
        input_snapshot, "_copy", Mock(side_effect=OSError("test failure"))
    )
    services.state.last_job_dir = "previous"
    response = client.post("/api/generate", json={})
    assert response.status_code == 400 and "copy" in response.json()["error"]
    worker.assert_not_called()
    assert services.state.last_job_dir == "previous"


def test_database_changes_during_validation_do_not_change_captured_profiles(
    tmp_path, monkeypatch
):
    from backend.services.generation_service import GenerationService

    root = tmp_path / "inputs"
    generate(root)
    client, services = _app(root, saved=True)
    validate = GenerationService._validate_inputs

    def change_profiles(self, *args):
        services.repository.update_instructor("0201", {"can_teach_adapted": 0})
        return validate(self, *args)

    monkeypatch.setattr(GenerationService, "_validate_inputs", change_profiles)
    result = client.post("/api/generate", json={})
    assert result.status_code == 200, result.text
    assert any(
        row["class_id"] == "001" and row["instructor_id"] == "0201"
        for row in result.json()["matches"]
    )
    assert services.repository.get_instructor("0201")["can_teach_adapted"] == 0
