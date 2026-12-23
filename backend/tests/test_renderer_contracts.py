"""Exercise the documented projections against the live application, including stale writers."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter, ValidationError

from backend import api_contracts as wire, server
from backend.tests.roster_support import _post_bundle, _test_services, make_bundle, ready_run
from backend.tests.test_slot_selection import POOL, roster, selection
from backend.tests.test_weekly_workspace import preview as dated_preview


def check(model, response, status=200):
    assert response.status_code == status
    return TypeAdapter(model).validate_json(response.content, strict=True)


def test_single_slot_projection_keeps_old_fields(tmp_path, monkeypatch):
    services, client, files = ready_run(tmp_path, monkeypatch)
    check(wire.ImportResult, _post_bundle(client, make_bundle(files=files)))
    settings = client.get("/api/settings")
    check(wire.Settings, settings)
    assert "last_selected_files" in settings.json()
    choice = check(wire.ChoiceRequired, client.post("/api/generate", json={}), 409)
    generated = check(wire.Generation, client.post("/api/generate", json={
        "assignment_choice": "keep", "assignment_fingerprint": choice["assignment_fingerprint"]}))
    assert generated["matches"][0]["instructor_id"] == "00301"
    job_id = Path(services.state.last_job_dir).name
    check(wire.Workspace, client.post("/api/weekly/from-run/" + job_id))


def test_workspace_versions_and_finalized_slot(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "GENERATE_RATE_LIMIT_SECONDS", 0)
    client = TestClient(server.create_app(_test_services(tmp_path)))
    check(wire.NoWorkspace, client.get("/api/weekly"))
    check(wire.DatedWeek, dated_preview(client))
    week = check(wire.Workspace, client.post("/api/weekly/preview", data={
        "mode": "shared", "choice": "reassign",
    }, files={"bundle": ("export.json", roster([2])), "profiles": ("pool.csv", POOL)}))
    base = "/api/weekly/" + week["id"]
    check(wire.Relationships, client.get(base + "/history"))
    check(wire.ImportSummary, client.get(base + "/import-summary"))
    check(wire.Corrections, client.get(base + "/history-corrections"))
    options = selection(week["slots"], [0])
    first = check(wire.Workspace, client.post(base + "/choices", json=options))
    # The legacy request above omits version. A stale version must not clear a newer revision.
    check(wire.ApiError, client.post(base + "/choices", json=dict(options, version=week["version"])), 409)
    assert client.get("/api/weekly").json()["revision"] == first["revision"]
    latest = check(wire.Workspace, client.post(base + "/choices", json=dict(options, version=first["version"])))

    def run(revision):
        return client.post(base + "/run", json={"confirmed": True, "revision": revision})

    check(wire.ApiError, run(first["revision"]), 409)
    assert check(wire.Workspace, run(latest["revision"]))["phase"] == "running"
    done = check(wire.Workspace, client.get("/api/weekly"))
    ids = list(done["slots"][0]["results"])
    body = {"action": "finalize", "scope": {"0": ids}, "version": done["version"]}
    plan = check(wire.Proposal, client.post(base + "/review", json=body))
    assert plan["eligible"] == 2
    confirm = {"token": plan["token"], "apply": True}
    final = check(wire.Workspace, client.post(base + "/confirm", json=confirm))
    assert final["slots"][0]["finalized"] and final["version"] != done["version"]
    check(wire.ApiError, client.post(base + "/confirm", json=confirm), 409)
    check(wire.ApiError, client.post(base + "/review", json=body), 409)
    body.update(version=final["version"], action="regenerate")
    assert check(wire.Proposal, client.post(base + "/review", json=body))["eligible"] == 0
    assert check(wire.Workspace, client.get("/api/weekly")) == final
    url = base + "/reports/assignment.csv"
    check(wire.ApiError, client.get(url, params={"version": done["version"]}), 409)
    assert client.get(url, params={"version": final["version"]}).headers["content-type"].startswith("text/csv")
    body["scope"] = {"0": [1]}
    check(wire.ApiError, client.post(base + "/review", json=body), 400)


def test_literal_identity_and_openapi():
    typed = TypeAdapter(wire.Existing)
    assert [typed.validate_python(dict(class_id=k, instructors=[]))["class_id"] for k in ("001", "1")] == ["001", "1"]
    with pytest.raises(ValidationError):
        typed.validate_python(dict(class_id=1, instructors=[]))
    paths = server.app.openapi()["paths"]
    assert paths["/api/weekly"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]["anyOf"]
    assert paths["/api/generate"]["post"]["responses"]["409"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/ChoiceRequired"}
    assert "multipart/form-data" in paths["/api/weekly/preview"]["post"]["requestBody"]["content"]
    report = paths["/api/weekly/{batch_id}/reports/{kind}.{extension}"]["get"]
    assert set(report["responses"]["200"]["content"]) == {"text/csv", "application/pdf"}
