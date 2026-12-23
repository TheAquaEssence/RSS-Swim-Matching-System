"""Selected instructor IDs and saved profile readiness, independent of generation."""

import json
import shutil
import sqlite3
import subprocess
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import db, server


URL = "/api/instructors/pool-readiness"
PROFILES = (
    "instructor_id,first_name,last_name,primary_color_id,secondary_color_id,"
    "primary_style_id,secondary_style_id,can_teach_babies,can_teach_adults,can_teach_adapted\n"
    "007,Synthetic,One,1,2,3,4,0,0,0\n"
    "008,Synthetic,Two,1,,3,4,1,0,0\n"
    "009,Synthetic,Three,1,2,3,4,0,1,0\n"
    "unselected,Synthetic,Four,1,2,3,4,1,1,1\n"
)


@pytest.fixture
def pool(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "_db_path", None)
    paths = replace(server.DEFAULT_BACKEND_PATHS, database_path=tmp_path / "profiles.db")
    settings = server.make_default_settings()
    services = server.create_application_services(
        paths=paths, initial_settings=settings, persist_settings=False,
    )
    source = tmp_path / "available.csv"
    source.write_text("instructor_id\n007\n", encoding="utf-8")
    settings["use_db_instructors"] = True
    settings["last_selected_files"]["instructors"] = str(source)
    return TestClient(server.create_app(services)), services.repository, settings, source


def test_selected_profiles(pool):
    client, repository, settings, source = pool
    repository.apply_instructors_import(PROFILES, ["007", "008", "009", "unselected"])
    repository.update_instructor("009", {"can_teach_adapted": 2})
    source.write_text("instructor_id,first_name\n 007 ,Ignored\n7,Other\n008,X\n009,Y\n", encoding="utf-8-sig")
    before = deepcopy(settings), source.read_bytes(), repository.list_instructors()
    response = client.get(URL, params={"instructor_id": "unselected", "path": "other.csv"})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    data = response.json()
    assert data["ok"] and data["mode"] == "database"
    assert data["status"] == "needs_completion"
    assert data["selected_ids"] == ["007", "7", "008", "009"]
    assert data["complete_ids"] == ["007"]
    assert data["missing_ids"] == ["7"]
    assert data["incomplete_ids"] == ["008", "009"]
    assert data["missing_fields"] == {
        "008": ["secondary_color_id"],
        "009": ["can_teach_adapted"],
    }
    for private in ("Synthetic", "Ignored", "unselected", str(source.parent)):
        assert private not in response.text
    assert before == (settings, source.read_bytes(), repository.list_instructors())

    source.write_text("instructor_id\n008\n", encoding="utf-8")
    assert client.get(URL).json()["incomplete_ids"] == ["008"]
    repository.update_instructor("008", {"secondary_color_id": 2})
    refreshed = client.get(URL).json()
    assert refreshed["status"] == "complete"
    assert refreshed["complete_ids"] == ["008"]


def test_no_pool_or_demo(pool):
    client, repository, settings, _ = pool
    repository.apply_instructors_import(PROFILES, ["007"])
    settings["last_selected_files"]["instructors"] = ""
    response = client.get(URL)
    assert response.status_code == 200
    assert response.json()["status"] == "no_pool"
    assert not response.json()["selected_ids"]
    assert settings["last_selected_files"]["instructors"] == ""
    settings["last_selected_files"]["instructors"] = settings["default_files"]["instructors"]
    demo = client.get(URL).json()
    assert demo["status"] == "demo_pool"
    assert not demo["complete_ids"]


def test_demo_confirmation_lists_only_available_ids_without_saved_profiles(pool, tmp_path):
    client, repository, settings, _ = pool
    source = tmp_path / "examples" / "demo" / "matching" / "instructors.csv"
    source.parent.mkdir(parents=True)
    source.write_text("instructor_id,available_for_slot\n007,1\n008,0\n", encoding="utf-8")
    settings["last_selected_files"]["instructors"] = str(source)
    repository.apply_instructors_import(PROFILES, ["007"])
    demo = client.get(URL).json()
    assert demo["status"] == "demo_pool"
    assert demo["selected_ids"] == ["007"]
    assert demo["complete_ids"] == demo["incomplete_ids"] == []


def test_invalid_pool(pool):
    client, _, _, source = pool
    source.write_text("instructor_id\n007\n 007 \n", encoding="utf-8")
    response = client.get(URL)
    assert response.status_code == 200
    assert response.json()["status"] == "duplicate_ids"
    assert response.json()["duplicate_ids"] == ["007"]
    for contents in ("first_name\nX\n", "instructor_id\n", "instructor_id\n007\n  \n",
                     "instructor_id,instructor_id\n1,2\n", 'instructor_id\n"007'):
        source.write_text(contents, encoding="utf-8")
        data = client.get(URL).json()
        assert data["status"] == "invalid_pool"
        assert not data["complete_ids"]
    source.unlink()
    assert client.get(URL).json()["status"] == "invalid_pool"


def test_database_states(pool, monkeypatch):
    client, repository, _, _ = pool
    response = client.get(URL)
    assert response.status_code == 200
    assert response.json()["status"] == "empty_database"
    assert response.json()["missing_ids"] == ["007"]

    def unavailable():
        raise sqlite3.OperationalError("private database details")

    with monkeypatch.context() as patch:
        patch.setattr(repository, "list_instructors", unavailable)
        response = client.get(URL)
        assert response.json()["status"] == "database_unavailable"
        assert not response.json()["missing_ids"]
        assert "private database details" not in response.text
    repository.db_path.unlink()
    assert client.get(URL).json()["status"] == "database_unavailable"
    assert not repository.db_path.exists()


def test_csv_mode(pool, monkeypatch):
    client, repository, settings, source = pool
    settings["use_db_instructors"] = False
    source.write_text(PROFILES.replace("unselected", "010"), encoding="utf-8")
    monkeypatch.setattr(repository, "list_instructors", lambda: pytest.fail("CSV mode queried profiles"))
    response = client.get(URL)
    assert response.status_code == 200
    data = response.json()
    assert data["mode"] == "csv" and data["status"] == "needs_completion"
    assert data["complete_ids"] == ["007", "009", "010"] and not data["missing_ids"]
    assert data["missing_fields"] == {"008": ["secondary_color_id"]}
    assert "Synthetic" not in response.text
    source.write_text(PROFILES.replace("unselected", "010").replace("1,,3,4", "1,2,3,4"), encoding="utf-8")
    assert client.get(URL).json()["status"] == "complete"
    source.write_text("instructor_id\n007\n", encoding="utf-8")
    assert client.get(URL).json()["status"] == "csv_needs_profiles"


@pytest.mark.skipif(not shutil.which("node"), reason="Node required for renderer workflow")
def test_pool_controls():
    frontend = Path(__file__).resolve().parents[2] / "frontend"
    script = r"""
    const elements = {};
    const element = id => elements[id] ??= {
      disabled: false, classList: {add(){}, remove(){}, toggle(name, on) { this[name] = on; }},
      replaceChildren(...items) { this.items = items.map(item => item.textContent); },
      addEventListener(type, fn) { this[type] = fn; }
    };
    global.document = {getElementById: element, createElement: () => ({})};
    global.window = {
      AquaDesktop: {dialogs: {openInputFile: async () => ({path: "/synthetic/slot.csv"})}}
    };
    const settings = {use_db_instructors: true, last_selected_files: {instructors: ""}};
    const files = settings.last_selected_files;
    const requests = [];
    global.fetch = async (url, opts) => {
      const body = JSON.parse(opts?.body || "{}");
      if (url === "/api/pick_file" || url === "/api/clear_file") {
        requests.push([url, body.purpose]);
        files[body.purpose] = body.selected_path || "";
      }
      if (url === "/api/settings/use_db_instructors") settings.use_db_instructors = body.enabled;
      const status = files.instructors ? "needs_completion" : "no_pool";
      const data = {ok: true, status, mode: settings.use_db_instructors ? "database" : "csv",
        selected_ids: ["007", "008", "<x>"], complete_ids: ["007"], incomplete_ids: ["008"], missing_ids: ["<x>"],
        missing_fields: {"008": ["secondary_color_id", "can_teach_adapted", "profile_completion"]}};
      return {ok: true, json: async () => url === "/api/settings" ? settings : data};
    };
    require("./settings_files.js");
    (async () => {
      const api = window.AquaSettingsFiles;
      api.wireSettingsFiles({setGenerateEnabled(){}});
      await api.refreshUiFromHost();
      const browse = element("instructorsBrowseButton"), clear = element("instructorsResetButton");
      const toggle = element("useDbInstructorsToggle"), meta = element("instructorsFileMeta");
      const result = {canPick: !browse.disabled, initial: meta.textContent, requests};
      await browse.click();
      result.canClear = !clear.disabled;
      result.selected = meta.textContent;
      result.unsafe = Boolean(meta.innerHTML);
      result.warning = element("instructorsIncompleteList").items;
      result.warned = !element("instructorsIncomplete").classList.hidden;
      toggle.checked = false;
      await toggle.change();
      result.csv = meta.textContent;
      toggle.checked = true;
      await toggle.change();
      await clear.click();
      result.cleared = meta.textContent;
      result.warningCleared = element("instructorsIncomplete").classList.hidden;
      result.words = [["profile_completion"], ["first_name", "can_teach_babies", "can_teach_adults", "can_teach_adapted"]]
        .map(api.describeMissingFields);
      console.log(JSON.stringify(result));
    })();
    """
    result = subprocess.run(["node", "-e", script], cwd=frontend, capture_output=True,
                            text=True, encoding="utf-8", check=True)
    view = json.loads(result.stdout)
    assert view["canPick"] and view["canClear"]
    assert view["requests"] == [["/api/pick_file", "instructors"], ["/api/clear_file", "instructors"]]
    assert "select" in view["initial"].lower() and view["initial"] == view["cleared"]
    assert not view["unsafe"]
    for detail in ("slot.csv", "007", "008", "<x>", "missing", "incomplete", "Manage Instructors"):
        assert detail in view["selected"]
    assert view["warned"] and view["warningCleared"]
    assert view["warning"] == ["Instructor 008: secondary color, adapted qualification"]
    assert view["words"] == ["confirmed values", "first name, all teaching qualifications"]
    assert "CSV" in view["csv"] and "Edit instructor profiles" in view["csv"]
    assert "Manage Instructors" not in view["csv"]


@pytest.mark.parametrize("text", [
    "instructor_id\nnot-a-number\n",
    "instructor_id,name,name\n007,X,Y\n",
    "instructor_id,Staff ID\n007,008\n",
    "instructor_id, Instructor_ID\n007,008\n",
])
def test_reject_ambiguous_pool_before_display(pool, text):
    client, _, _, source = pool
    source.write_text(text, encoding="utf-8")
    data = client.get(URL).json()
    assert data["status"] == "invalid_pool"
    assert data["selected_ids"] == []


def test_staff_list_and_supplement_use_only_available_ids(pool):
    client, repository, _, source = pool
    repository.apply_instructors_import(PROFILES, ["007", "009"])
    for text in (
        "Staff ID,Name,Status,Position\n007,New Name,Active,Instructor\n009,Other,Inactive,Instructor\n",
        "instructor_id,available_for_slot\n007,1\n009,0\n",
    ):
        source.write_text(text, encoding="utf-8")
        data = client.get(URL).json()
        assert data["status"] == "complete"
        assert data["selected_ids"] == data["complete_ids"] == ["007"]
    source.write_text("instructor_id,available_for_slot\n009,0\n", encoding="utf-8")
    assert client.get(URL).json()["status"] == "no_pool"
