"""Read-only, operator-facing checks for the selected slot before matching."""

import json
import shutil
import subprocess
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from backend import server
from backend.services import source_readiness
from backend.jackrabbit_bundle import STUDENTS_FILE
from backend.tests.roster_support import (
    _post_bundle, _test_services, complete_profile, make_bundle, mixed_files,
)


HEADER = "class_id,day_of_week,start_time,end_time,swimmer_1_id,swimmer_2_id\n"
PAIR = "001,Mon,09:00,09:30,011,012\n"
SINGLE = "002,Mon,09:00,09:30,013,\n"
DEMO = server.APP_ROOT / "examples" / "demo" / "matching"


@pytest.mark.parametrize(("directory", "is_demo"), [
    ("examples/demo/matching", True),
    ("data/generated", True),
    ("data/source", False),
])
def test_run_source_classification(tmp_path, directory, is_demo):
    assert source_readiness.synthetic_source(tmp_path / directory / "swimmers.csv") is is_demo


@pytest.fixture
def slot(tmp_path):
    services = _test_services(tmp_path)
    files = services.state.settings["last_selected_files"]
    for key, text in {
        "classes": HEADER + PAIR + SINGLE,
        "swimmers": (
            "swimmer_id,first_name,last_name,age,skill_level,has_special_needs,swimmer_type_id,notes\n"
            "011,PrivateMarker,One,8,4,0,,PrivateNote\n012,Sample,Two,9,5,1,1,\n013,Sample,Three,8,4,0,1,\n"
        ),
        "instructors": (
            "instructor_id,first_name,last_name,primary_color_id,secondary_color_id,"
            "primary_style_id,secondary_style_id,can_teach_babies,can_teach_adults,can_teach_adapted\n"
            "031,Sample,Coach,1,2,1,2,0,0,1\n032,Another,Coach,1,2,1,2,0,0,0\n"
        ),
        "historical_pairings": "swimmer_id,instructor_id,session,num_sessions\n011,031,Past,1\n",
    }.items():
        path = tmp_path / f"{key}.csv"
        path.write_text(text, encoding="utf-8")
        files[key] = str(path)
    return TestClient(server.create_app(services)), services, files


def readiness(client):
    response = client.get("/api/settings")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    return response.json().get("source_readiness", {})


@pytest.mark.parametrize("invalid", [False, True])
def test_preview_uses_private_scratch_and_removes_it(slot, monkeypatch, invalid):
    client, services, files = slot
    if invalid:
        Path(files["classes"]).write_text(HEADER + PAIR + PAIR, encoding="utf-8")
    check = Mock(wraps=source_readiness._check_slot)
    monkeypatch.setattr(source_readiness, "_check_slot", check)
    assert readiness(client)["status"] == ("blocked" if invalid else "ready")
    scratch = check.call_args.args[-1]
    assert scratch.is_relative_to(services.paths.app_data_root)
    assert not scratch.exists()


def test_generated_pool_is_demo_in_both_previews(slot, tmp_path):
    client, _, files = slot
    generated = tmp_path / "data" / "generated" / "instructors.csv"
    generated.parent.mkdir(parents=True)
    shutil.copyfile(files["instructors"], generated)
    files["instructors"] = str(generated)
    assert readiness(client)["status"] == "blocked"
    assert client.get("/api/instructors/pool-readiness").json()["status"] == "demo_pool"


def test_preview_is_read_only_and_preserves_groups(slot, tmp_path):
    client, services, files = slot
    settings = deepcopy(services.state.settings)
    before = {path: path.read_bytes() for path in tmp_path.glob("*.csv")}
    report = readiness(client)
    assert report.get("status") == "ready"
    assert report["can_generate"] and report["group_count"] == 2
    assert report["pool"]["usable"] == 2
    assert services.state.settings == settings
    assert before == {path: path.read_bytes() for path in tmp_path.glob("*.csv")}
    assert not services.paths.settings_path.exists()
    assert not list(services.paths.jobs_dir.glob("*"))
    assert not any(value in json.dumps(report) for value in (str(tmp_path), "PrivateMarker", "PrivateNote"))

    Path(files["classes"]).write_text(HEADER + PAIR + SINGLE + "003,Mon,09:00,09:30,,\n004,Mon,09:00,09:30,014,\n")
    swimmers = Path(files["swimmers"])
    swimmers.write_text(swimmers.read_text().replace("Two,9,5,1", "Two,,,"))
    report = readiness(client)
    assert report["status"] == "partial" and report["can_generate"]
    assert report["group_count"] == 4
    groups = {row["class_id"]: row for row in report["incomplete_groups"]}
    assert set(groups) == {"001", "003", "004"}
    assert groups["001"]["ids"] == ["011", "012"]
    assert groups["001"]["missing_information"] == {"012": ["age", "skill_level", "has_special_needs"]}
    assert groups["003"]["missing_information"] == {"class": ["registered_swimmers"]}
    assert groups["004"]["missing_information"] == {"014": ["swimmer_record"]}
    assert all(row["reason"] for row in groups.values())


@pytest.mark.parametrize(("classes", "message"), [
    ("class_id,day_of_week,start_time,end_time\n001,Mon,09:00,09:30\n", "swimmer_1_id"),
    (HEADER + PAIR + SINGLE.replace("013", "012"), "membership"),
    (HEADER + PAIR + SINGLE.replace("09:00,09:30", "10:00,10:30"), "Multiple time slots"),
], ids=["no-links", "duplicate", "multiple-slots"])
def test_invalid_booking_is_selected_but_blocked(slot, classes, message):
    client, _, files = slot
    Path(files["classes"]).write_text(classes)
    report = readiness(client)
    assert report.get("status") == "blocked"
    assert report["sources"]["classes"]["selected"] and not report["can_generate"]
    assert report["error_kind"] == "invalid_input" and message in report["error"]


def test_bundle_student_conversion_and_saved_pool(slot):
    client, _, files = slot
    bundle = mixed_files("level")
    assert _post_bundle(client, make_bundle(files=bundle)).status_code == 200
    complete_profile(client, "00301")
    report = readiness(client)
    assert report.get("status") == "partial"
    assert report["pool"]["usable"] == 1 and report["pool"]["excluded"] == 1
    group, = report["incomplete_groups"]
    assert group["ids"] == ["00101", "00102"]
    assert group["missing_information"] == {"00101": ["skill_level"]}
    source = Path(files["swimmers"]).parent / "standalone.csv"
    source.write_text(mixed_files("age")[STUDENTS_FILE], newline="")
    assert client.post("/api/pick_file", json={"purpose": "swimmers", "selected_path": str(source)}).is_success
    group, = readiness(client)["incomplete_groups"]
    assert group["missing_information"] == {"00101": ["age"]}
    assert source.read_bytes() == mixed_files("age")[STUDENTS_FILE].encode()


@pytest.mark.parametrize("key", ["classes", "swimmers", "instructors", "historical_pairings"])
def test_vanished_selection_stays_visible_and_blocks_generation(slot, key, monkeypatch):
    client, _, files = slot
    gone = files[key]
    Path(gone).unlink()
    solver = Mock(side_effect=RuntimeError("unexpected worker call"))
    monkeypatch.setattr(server, "run_solver", solver)
    settings = client.get("/api/settings").json()
    assert settings["last_selected_files"][key] == gone
    assert settings["source_readiness"]["error_kind"] == "missing_input_file"
    response = client.post("/api/generate", json={})
    assert response.status_code == 400 and response.json()["error_kind"] == "missing_input_file"
    solver.assert_not_called()


@pytest.mark.parametrize("key", ["swimmers", "historical_pairings"])
def test_demo_contamination_is_rejected_even_without_preview(slot, key, monkeypatch):
    client, _, files = slot
    files[key] = str(DEMO / f"{key}.csv")
    solver = Mock(side_effect=RuntimeError("unexpected worker call"))
    monkeypatch.setattr(server, "run_solver", solver)
    response = client.post("/api/generate", json={})
    assert response.status_code == 400
    assert response.json()["error_kind"] == "invalid_input"
    assert "demo" in response.json()["error"].lower()
    solver.assert_not_called()
    report = readiness(client)
    assert report["sources"][key]["synthetic"] and not report["can_generate"]


def test_demo_edits_keep_origin_and_cleared_history_stays_off(slot):
    client, _, files = slot
    original = files["classes"]
    for key in ("classes", "swimmers", "instructors"):
        files[key] = str(DEMO / f"{key}.csv")
    assert client.post("/api/clear_file", json={"purpose": "historical_pairings"}).is_success
    current = client.get("/api/swimmers/current").json()
    assert client.post("/api/swimmers/current", json={
        "version": current["version"], "swimmer_id": "00101", "changes": {"notes": "Example"},
    }).is_success
    report = readiness(client)
    assert report.get("can_generate") is True
    assert report["sources"]["swimmers"]["synthetic"]
    assert not report["sources"]["historical_pairings"]["selected"]
    assert client.post("/api/pick_file", json={"purpose": "classes", "selected_path": original}).is_success
    assert client.post("/api/pick_file", json={
        "purpose": "instructors", "selected_path": str(Path(original).with_name("instructors.csv")),
    }).is_success
    assert not readiness(client)["can_generate"]


def test_empty_pool_allows_review_and_invalid_history_blocks(slot):
    client, _, files = slot
    Path(files["instructors"]).write_text("instructor_id\n")
    report = readiness(client)
    assert report.get("status") == "partial"
    assert report["can_generate"] and report["pool"]["usable"] == 0
    assert [row["class_id"] for row in report["incomplete_groups"]] == ["001", "002"]
    Path(files["historical_pairings"]).write_text("swimmer_id,instructor_id,session,num_sessions\n011,031,Past,0\n")
    report = readiness(client)
    assert not report["can_generate"] and "num_sessions" in report["error"]


def test_cleared_swimmers_do_not_reappear(slot):
    client, _, _ = slot
    assert client.post("/api/clear_file", json={"purpose": "swimmers"}).is_success
    settings = client.get("/api/settings").json()
    assert settings["last_selected_files"]["swimmers"] == ""
    assert not settings["source_readiness"]["can_generate"]
    assert client.post("/api/generate", json={}).status_code == 400


@pytest.mark.skipif(not shutil.which("node"), reason="Node required for renderer workflow")
def test_renderer_checks_sources_and_redacts_unexpected_errors():
    script = r"""
    const elements = {};
    const element = id => elements[id] ??= {
      classList: {add(){}, remove(){}, toggle(){}}, addEventListener(){}
    };
    global.document = {getElementById: element};
    global.getElementByIdOrThrow = element;
    global.window = {};
    global.esc = value => String(value).replaceAll("<", "&lt;");
    global.fetch = async () => ({ok:true, json:async () => ({ok:true,mode:"csv",status:"complete",selected_ids:["1"],complete_ids:["1"],incomplete_ids:[]})});
    require("./settings_files.js");
    require("vm").runInThisContext(require("fs").readFileSync("generate_flow.js","utf8"));
    (async () => {
      const api = window.AquaSettingsFiles;
      api.wireSettingsFiles({setGenerateEnabled});
      const settings = {last_selected_files:{classes:"c.csv",swimmers:"s.csv",instructors:"i.csv"}};
      await api.refreshUiFromHost(settings);
      const unchecked = element("generateButton").disabled;
      settings.source_readiness = {status:"blocked",can_generate:false,error_kind:"invalid_input",
        error:"Missing swimmer_1_id",sources:{swimmers:{selected:true,synthetic:true}}};
      await api.refreshUiFromHost(settings);
      const blocked = element("generateButton").disabled;
      const message = element("runReadinessStatus").textContent;
      const meta = element("swimmersFileMeta").textContent;
      settings.source_readiness = {status:"partial",can_generate:true,group_count:2,pool:{usable:1,excluded:1},
        incomplete_groups:[{class_id:"001",ids:["011","012"],reason:"012 missing age"}]};
      await api.refreshUiFromHost(settings);
      const partial = !element("generateButton").disabled;
      const text = Object.values(elements).map(e => e.textContent || e.innerHTML || "").join(" ");
      const invalid = renderGenerateErrorHtml({error_kind:"invalid_input",error:"Check <swimmer_1_id>"});
      const unexpected = renderGenerateErrorHtml({error_kind:"unknown",error:"PrivateMarker"});
      console.log(JSON.stringify({unchecked,blocked,message,meta,partial,text,invalid,unexpected}));
    })();
    """
    result = subprocess.run(["node", "-e", script], cwd=server.APP_ROOT / "frontend",
                            capture_output=True, text=True, encoding="utf-8", check=True)
    view = json.loads(result.stdout)
    assert view["unchecked"] and view["blocked"]
    assert "swimmer_1_id" in view["message"] and "demo" in view["meta"].lower()
    assert view["partial"] and "001" in view["text"] and "012" in view["text"] and "age" in view["text"]
    assert "&lt;swimmer_1_id" in view["invalid"]
    assert "PrivateMarker" not in view["unexpected"]
