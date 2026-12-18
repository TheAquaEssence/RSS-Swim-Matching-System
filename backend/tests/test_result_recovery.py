import json

import pytest
from fastapi.testclient import TestClient

from backend import server
from backend.services.result_recovery import recover_result, remember_result
from backend.tests.roster_support import _test_services


def test_recovery_rejects_missing_unassigned(tmp_path):
    job = tmp_path / "job_0123456789abcdef0123456789abcdef"
    job.mkdir()
    (job / "classes_filled.csv").write_text("class_id\n001\n", encoding="utf-8")
    result = {
        "ok": True,
        "matches": [],
        "unassigned": [],
        "result_files": {"classes_filled": "classes_filled.csv"},
        "summary": {},
    }
    remember_result(job)
    del result["unassigned"]
    (job / "result.json").write_text(json.dumps(result), encoding="utf-8")

    assert recover_result(tmp_path) == ""


@pytest.mark.parametrize("warnings", [None, ["Some historical pairings were ignored."]])
def test_latest_generation_result_preserves_optional_saved_warnings(tmp_path, warnings):
    services = _test_services(tmp_path)
    job = services.paths.jobs_dir / "job_0123456789abcdef0123456789abcdef"
    job.mkdir(parents=True)
    (job / "result.json").write_text(
        json.dumps({"ok": True, "result_files": {}, "matches": [], "unassigned": []}),
        encoding="utf-8",
    )
    if warnings is not None:
        (job / "generation_warnings.json").write_text(json.dumps(warnings), encoding="utf-8")
    services.state.last_job_dir = str(job)

    response = TestClient(server.create_app(services)).get("/api/latest_generation_result")

    assert response.status_code == 200
    payload = response.json()
    assert payload["has_result"] is True
    if warnings is None:
        assert "warnings" not in payload
    else:
        assert payload["warnings"] == warnings
