"""Functional contract tests for the rankings editor endpoints."""

import csv
import json
from copy import deepcopy
from dataclasses import dataclass, replace
from pathlib import Path
from shutil import copyfile

import pytest
from fastapi.testclient import TestClient

from backend import db, server
from backend.launch_auth import LAUNCH_TOKEN_HEADER, LaunchTokenAuth
from backend.services.rankings_editor import build_ranking_rows

LOAD = "/api/rankings_editor/load"
SAVE = "/api/rankings_editor/save"


@dataclass(frozen=True)
class RankingFiles:
    kind: str
    purpose: str
    lookup_key: str
    lookup: Path
    rankings: Path
    swimmer_types: Path

    @property
    def selected_files(self) -> dict[str, Path]:
        return {
            self.purpose: self.rankings,
            self.lookup_key: self.lookup,
            "swimmer_types": self.swimmer_types,
        }


def _file_bytes(path: Path) -> bytes | None:
    return path.read_bytes() if path.is_file() else None


@pytest.fixture(autouse=True)
def default_settings_unchanged(isolated_settings):
    # Depends on isolated_settings so this check runs before it restores settings.
    state = server.application_services.state
    settings_path = server.application_services.paths.settings_path
    with state.settings_lock:
        before = deepcopy(state.settings)
    before_bytes = _file_bytes(settings_path)
    yield
    with state.settings_lock:
        assert state.settings == before
    assert _file_bytes(settings_path) == before_bytes


@pytest.fixture(params=[("color", "personality_colors"), ("style", "instructor_styles")], ids=["color", "style"])
def files(tmp_path, request):
    kind, lookup_key = request.param
    purpose = f"swimmer_type_{kind}_rankings"
    rankings = tmp_path / f"{purpose}.csv"
    rankings.write_text(
        f"swimmer_type_id,{kind}_id,rank\n01,01,1\n01,2,2\n2,2,1\n2,01,2\n",
        encoding="utf-8",
    )
    lookup = tmp_path / f"{lookup_key}.csv"
    lookup.write_text(
        f"{kind}_id,{kind}_name,traits\n01,First,Original\n2,Second,Alternate\n",
        encoding="utf-8",
    )
    types = tmp_path / "swimmer_types.csv"
    types.write_text("swimmer_type_id,swimmer_type_name\n01,Nervous\n2,Fearless\n", encoding="utf-8")
    return RankingFiles(kind, purpose, lookup_key, lookup, rankings, types)


@pytest.fixture
def services(tmp_path, files, monkeypatch):
    # The current repository still binds SQLite to a process-wide path.
    monkeypatch.setattr(db, "_db_path", None)
    app_data = tmp_path / "app-data"
    paths = replace(
        server.DEFAULT_BACKEND_PATHS,
        app_root=tmp_path / "bundle",
        app_data_root=app_data,
        jobs_dir=app_data / "jobs",
        settings_path=app_data / "settings" / "user_settings.json",
        database_path=app_data / "data" / "aqua_essence.db",
        writable_resources_dir=app_data / "resources",
    )
    settings = server.make_default_settings()
    for key, path in files.selected_files.items():
        settings["default_files"][key] = settings["last_selected_files"][key] = str(path)
    return server.create_application_services(
        paths=paths, initial_settings=settings, persist_settings=False, launch_token="",
    )


@pytest.fixture
def client(services):
    return TestClient(server.create_app(services))


def _load(client, files):
    response = client.post(LOAD, json={"purpose": files.purpose})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    return response.json()


def _payload(loaded, items, order):
    return {
        "purpose": loaded["purpose"],
        "items": items,
        "swimmer_types": [
            {"id": swimmer_type["id"], "item_keys": list(order)}
            for swimmer_type in loaded["swimmer_types"]
        ],
    }


def _assert_saved(response, *, lookup_updated):
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        "ok": True, "lookup_updated": lookup_updated, "workbook_synced": False, "workbook_warning": "",
    }


def _rows(path):
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_load_returns_complete_frontend_contract(client, files):
    loaded = _load(client, files)

    first = {"client_key": "existing-01", "id": "01", "name": "First", "rank": 1}
    second = {"client_key": "existing-2", "id": "2", "name": "Second", "rank": 2}
    version = loaded.pop("version")
    assert len(version) == 64 and version == _load(client, files)["version"]
    assert loaded == {
        "ok": True,
        "purpose": files.purpose,
        "kind": files.kind,
        "item_singular": files.kind,
        "item_plural": f"{files.kind}s",
        "rankings_path": str(files.rankings),
        "lookup_path": str(files.lookup),
        "swimmer_types": [
            {"id": "01", "name": "Nervous", "items": [first, second]},
            {"id": "2", "name": "Fearless", "items": [{**second, "rank": 1}, {**first, "rank": 2}]},
        ],
    }


def test_new_item_round_trips_with_assigned_lookup_id(client, files):
    loaded = _load(client, files)
    existing = loaded["swimmer_types"][0]["items"]
    items = [*existing, {"client_key": "new-third", "id": None, "name": "Third", "is_new": True}]
    order = ["new-third", *(item["client_key"] for item in existing)]

    response = client.post(SAVE, json=_payload(loaded, items, order))

    _assert_saved(response, lookup_updated=True)
    id_col, name_col = f"{files.kind}_id", f"{files.kind}_name"
    assert _rows(files.lookup)[-1] == {id_col: "3", name_col: "Third", "traits": ""}
    assert [row for row in _rows(files.rankings) if row[id_col] == "3"] == [
        {"swimmer_type_id": "01", id_col: "3", "rank": "1"},
        {"swimmer_type_id": "2", id_col: "3", "rank": "1"},
    ]
    reloaded = _load(client, files)
    for swimmer_type in reloaded["swimmer_types"]:
        assert [(item["id"], item["name"]) for item in swimmer_type["items"]] == [
            ("3", "Third"), ("01", "First"), ("2", "Second"),
        ]


def test_omitting_saved_item_cannot_delete_it(client, files):
    loaded = _load(client, files)
    kept = loaded["swimmer_types"][0]["items"][0]
    before = {path: path.read_bytes() for path in (files.lookup, files.rankings)}
    response = client.post(SAVE, json=_payload(loaded, [kept], [kept["client_key"]]))
    assert response.status_code == 400
    assert "cannot be deleted" in response.json()["error"]
    assert {path: path.read_bytes() for path in before} == before


def test_reordering_existing_items_keeps_lookup_and_round_trips(client, files):
    loaded = _load(client, files)
    first, second = loaded["swimmer_types"][0]["items"]
    before_lookup = _rows(files.lookup)
    payload = _payload(loaded, [first, second], [second["client_key"], first["client_key"]])

    _assert_saved(client.post(SAVE, json=payload), lookup_updated=False)

    assert _rows(files.lookup) == before_lookup
    for swimmer_type in _load(client, files)["swimmer_types"]:
        assert swimmer_type["items"] == [{**second, "rank": 1}, {**first, "rank": 2}]


@pytest.mark.parametrize("invalid", ["missing", "duplicate", "duplicate_client_key"])
def test_invalid_order_leaves_writable_csvs_unchanged(client, files, monkeypatch, invalid):
    loaded = _load(client, files)
    first, second = loaded["swimmer_types"][0]["items"]
    items = [first, second]
    key = first["client_key"]
    order = [key, key] if invalid == "duplicate" else [key]
    message = f"{files.kind.capitalize()} rankings: " + ("duplicate ranking" if invalid == "duplicate" else "incomplete rankings")
    if invalid == "duplicate_client_key":
        items = [first, {**second, "client_key": key}]
        message = "Each rankings item needs a unique key"
    before = {path: path.read_bytes() for path in (files.lookup, files.rankings)}

    def unexpected_provisioning(*args, **kwargs):
        pytest.fail("Invalid order reached writable resource provisioning")

    monkeypatch.setattr(server, "get_writable_setting_path", unexpected_provisioning)
    payload = _payload(loaded, items, [key, second["client_key"]])
    payload["swimmer_types"][-1]["item_keys"] = order
    response = client.post(SAVE, json=payload)

    assert response.status_code == 400
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["ok"] is False
    assert message in response.json()["error"]
    assert {path: path.read_bytes() for path in before} == before


def test_save_provisions_bundled_rankings_and_lookup_without_editing_originals(client, services, files):
    bundled = {}
    for key, path in files.selected_files.items():
        relative_path = Path("data/source") / path.name
        source = services.paths.app_root / relative_path
        source.parent.mkdir(parents=True, exist_ok=True)
        copyfile(path, source)
        services.state.settings["last_selected_files"][key] = relative_path.as_posix()
        bundled[key] = source
    before = {path: path.read_bytes() for path in bundled.values()}
    loaded = _load(client, files)
    assert loaded["rankings_path"] == str(bundled[files.purpose])
    assert loaded["lookup_path"] == str(bundled[files.lookup_key])
    items = loaded["swimmer_types"][0]["items"]
    items[0]["name"] = "Edited"
    _assert_saved(
        client.post(SAVE, json=_payload(loaded, items, ["existing-2", "existing-01"])),
        lookup_updated=True,
    )

    reloaded = _load(client, files)
    settings = json.loads(services.paths.settings_path.read_text(encoding="utf-8"))
    for key, response_key in [(files.purpose, "rankings_path"), (files.lookup_key, "lookup_path")]:
        destination = services.paths.writable_resources_dir / bundled[key].relative_to(services.paths.app_root)
        assert Path(reloaded[response_key]) == destination
        assert Path(settings["last_selected_files"][key]) == destination
        assert destination.read_bytes() != before[bundled[key]]
    assert {path: path.read_bytes() for path in before} == before


@pytest.mark.parametrize("route", [LOAD, SAVE])
def test_rankings_routes_apply_host_token_and_request_validation(services, files, route):
    token = "synthetic-rankings-token"
    secured = replace(services, launch_auth=LaunchTokenAuth.configured(token))
    client = TestClient(server.create_app(secured))
    payload = {"purpose": files.purpose}
    if route == SAVE:
        item = {"client_key": "existing-01", "id": "01", "name": "First"}
        payload.update(
            items=[item, {"client_key": "second", "id": "2", "name": "Second"}],
            swimmer_types=[{"id": type_id, "item_keys": ["existing-01", "second"]} for type_id in ("01", "2")],
        )

    response = client.post(route, json=payload)
    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"
    headers = {LAUNCH_TOKEN_HEADER: token}
    assert client.post(route, json=payload, headers={**headers, "Host": "outside.invalid"}).status_code == 400
    invalid = client.post(route, json={**payload, "unexpected": True}, headers=headers)
    assert invalid.status_code == 400
    assert invalid.headers["cache-control"] == "no-store"
    assert client.post(route, content=json.dumps(payload), headers={**headers, "Content-Type": "text/plain"}).status_code == 415
    assert client.post(route, json=payload, headers=headers).status_code == 200


def test_build_ranking_rows_preserves_inputs():
    lookup = [{"color_id": "01", "color_name": "First", "traits": "Original"},
              {"color_id": "9", "color_name": "Second", "traits": "Alternate"}]
    items = [{"client_key": "existing", "name": "First", "id": "01"},
             {"client_key": "second", "id": "9", "name": "Second"},
             {"client_key": "new", "name": "Third"}]
    swimmers = [{"id": "003", "item_keys": ["new", "existing", "second"]}]
    before = deepcopy((items, swimmers, lookup))

    updated_lookup, rankings, updated = build_ranking_rows(
        items, swimmers, list(lookup[0]), lookup, [{"swimmer_type_id": "003"}], "color_id", "color_name",
    )

    assert updated is True
    assert updated_lookup == [*lookup, {"color_id": "10", "color_name": "Third", "traits": ""}]
    assert rankings == [
        {"swimmer_type_id": "003", "color_id": "10", "rank": "1"},
        {"swimmer_type_id": "003", "color_id": "01", "rank": "2"},
        {"swimmer_type_id": "003", "color_id": "9", "rank": "3"},
    ]
    assert (items, swimmers, lookup) == before


def test_retired_positions_survive_new_types_and_cannot_be_overridden(client, files):
    reference = {"purpose": files.lookup_key}
    items = client.post("/api/reference_table/load", json=reference).json()["items"]
    items[0]["retired"] = True
    assert client.post("/api/reference_table/save", json={**reference, "items": items}).is_success
    with files.swimmer_types.open("a", encoding="utf-8") as stream:
        stream.write("3,New type\n")
    loaded = _load(client, files)
    first, second, new = loaded["swimmer_types"]
    assert first["items"][0]["retired"] and second["items"][1]["retired"]
    assert new["items"][1]["retired"]
    before = {path: path.read_bytes() for path in (files.lookup, files.rankings)}
    payload = _payload(loaded, first["items"], ["existing-2", "existing-01"])
    for index in (0, 2):
        for row, original in zip(payload["swimmer_types"], loaded["swimmer_types"]):
            row["item_keys"] = [item["client_key"] for item in original["items"]]
        payload["swimmer_types"][index]["item_keys"].reverse()
        response = client.post(SAVE, json=payload)
        assert response.status_code == 400 and "saved ranks" in response.json()["error"]
    items[0]["retired"] = False
    assert client.post("/api/reference_table/save", json={**reference, "items": items}).status_code == 400
    assert {path: path.read_bytes() for path in before} == before
