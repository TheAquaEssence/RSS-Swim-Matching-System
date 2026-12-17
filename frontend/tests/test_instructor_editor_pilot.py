"""Checks for the instructor editor UI pilot (#50). Evaluation branch only.

The contract test runs the real FastAPI routes on synthetic data and compares
the shape of each response with a committed fixture. The pilot's TypeScript
decoders read the same fixtures (ui/tests/contract.test.ts), so a backend change
that alters a response fails here first and then in the typed client.
Regenerate the fixtures with AQUA_UPDATE_UI_CONTRACT=1.
"""
from __future__ import annotations

import dataclasses
import json
import os
import re
import shutil
import subprocess
from copy import deepcopy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import server

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
PILOT = FRONTEND / "pilot"
CONTRACT = ROOT / "ui" / "tests" / "contract"

SEED_CSV = (
    "instructor_id,first_name,last_name,primary_color_id,secondary_color_id,"
    "primary_style_id,secondary_style_id,is_team_captain,can_teach_babies,"
    "can_teach_adults,can_teach_adapted,used_default_profile\n"
    "001,Avery,Example,1,2,1,2,0,1,0,1,0\n"
    "1,Blake,Sample,2,3,2,3,1,1,1,1,0\n"
    "0042,Casey,Synthetic,3,,1,,0,,,,0\n"
)
CHANGE_CSV = SEED_CSV.replace("001,Avery,Example,1,2", "001,Avery,Example,3,2") + "0099,Drew,Fixture,4,1,3,1,0,0,1,0,0\n"


@pytest.fixture
def client(tmp_path):
    paths = dataclasses.replace(
        server.DEFAULT_BACKEND_PATHS,
        app_data_root=tmp_path,
        database_path=tmp_path / "data" / "aqua_essence.db",
        settings_path=tmp_path / "settings" / "user_settings.json",
        jobs_dir=tmp_path / "jobs",
    )
    settings = deepcopy(server.make_default_settings())
    settings["use_db_instructors"] = True
    services = server.create_application_services(paths=paths, initial_settings=settings, persist_settings=False)
    with TestClient(server.create_app(services)) as test_client:
        yield test_client


def _shape(value):
    """JSON types by key; lists by their first item."""
    if isinstance(value, dict):
        return {key: _shape(item) for key, item in sorted(value.items())}
    if isinstance(value, list):
        return [_shape(value[0])] if value else []
    return type(value).__name__


def _responses(client) -> dict[str, object]:
    out: dict[str, object] = {}
    out["import_apply"] = client.post(
        "/api/instructors/import/apply",
        json={"csv": SEED_CSV, "accepted_ids": ["001", "1", "0042"], "operator": "Synthetic tester"},
    ).json()
    out["instructors"] = client.get("/api/instructors").json()
    out["instructor_patch"] = client.patch(
        "/api/instructors/001", json={"can_teach_adults": 1, "operator": "Synthetic tester"}
    ).json()
    out["instructor_patch_missing"] = client.patch("/api/instructors/01", json={"first_name": "X"}).json()
    out["stats"] = client.get("/api/instructors/stats").json()
    out["import_last"] = client.get("/api/instructors/import/last").json()
    out["import_preview"] = client.post(
        "/api/instructors/import/preview", files={"file": ("synthetic.csv", CHANGE_CSV, "text/csv")}
    ).json()
    out["import_undo"] = client.post("/api/instructors/import/undo", json={}).json()
    colors = client.post("/api/reference_table/load", json={"purpose": "personality_colors"}).json()
    # The route reports the source file's absolute path; keep it out of fixtures.
    out["reference_colors"] = {**colors, **({"path": "<local path>"} if "path" in colors else {})}
    settings = client.get("/api/settings").json()
    out["settings"] = {"use_db_instructors": settings["use_db_instructors"]}
    return out


def test_instructor_routes_match_the_pilot_contract_fixtures(client):
    responses = _responses(client)
    # String IDs keep their leading zeroes and stay distinct from "1".
    ids = [row["instructor_id"] for row in responses["instructors"]["instructors"]]
    assert sorted(ids) == ["001", "0042", "1"]

    if os.environ.get("AQUA_UPDATE_UI_CONTRACT"):
        CONTRACT.mkdir(parents=True, exist_ok=True)
        for name, body in responses.items():
            (CONTRACT / f"{name}.json").write_text(json.dumps(body, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    drift = []
    for name, body in responses.items():
        fixture = json.loads((CONTRACT / f"{name}.json").read_text(encoding="utf-8"))
        if _shape(fixture) != _shape(body):
            drift.append(name)
    assert not drift, f"API responses changed shape: {drift}. Update ui/src/api and rerun with AQUA_UPDATE_UI_CONTRACT=1."


def test_index_loads_the_pilot_as_one_local_module():
    html = (FRONTEND / "index.html").read_text(encoding="utf-8")
    modules = re.findall(r'<script type="module" src="([^"]+)"></script>', html)
    assert modules == ["./pilot/instructor-editor.js"]
    # The classic editor still loads first, so removing the module line restores it.
    assert html.index('<script src="./instructor_editor.js"></script>') < html.index(modules[0])
    assert (PILOT / "instructor-editor.js").is_file()


def test_built_assets_need_no_unsafe_eval_or_remote_imports():
    for path in PILOT.rglob("*.js"):
        text = path.read_text(encoding="utf-8")
        assert "eval(" not in text and "new Function" not in text, path
        for target in re.findall(r'(?:from|import)\s*\(?\s*"([^"]+)"', text):
            assert target.startswith("./") or target.startswith("../"), (path, target)


def test_pilot_assets_are_served_under_the_existing_csp(client):
    for asset, mime in (
        ("/pilot/instructor-editor.js", "application/javascript"),
        ("/pilot/vendor/react.js", "application/javascript"),
        ("/pilot/instructor-editor.css", "text/css"),
    ):
        response = client.get(asset)
        assert response.status_code == 200, asset
        assert response.headers["content-type"].startswith(mime)
        csp = response.headers["content-security-policy"]
        assert "script-src 'self';" in csp and "unsafe-eval" not in csp


@pytest.mark.skipif(not shutil.which("node"), reason="Node required for renderer workflow")
def test_classic_wiring_steps_aside_only_when_the_pilot_registered():
    script = r"""
    const assert = require("node:assert/strict");
    const fs = require("node:fs");
    const vm = require("node:vm");
    const looked = [];
    global.document = {
      getElementById(id) { looked.push(id); return null; },
      querySelectorAll() { return []; },
    };
    global.window = {AquaPilot: {instructorEditor: {open() {}}}};
    vm.runInThisContext(fs.readFileSync("instructor_editor.js", "utf8"));
    wireInstructorEditor();
    assert.deepEqual(looked, []);
    global.window = {};
    wireInstructorEditor();
    assert.ok(looked.includes("manageInstructorsButton"));
    """
    subprocess.run(["node", "-e", script], cwd=FRONTEND, check=True)
