"""Malformed JSON must not reach settings, editors, import history or generation."""

from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from backend import db, server
from backend.launch_auth import LaunchTokenAuth
from backend.tests.test_jackrabbit_bundle import _test_services


CSV = "instructor_id,first_name,last_name\n101,Example,Coach\n"
PAIRINGS = "swimmer_id,instructor_id,session\n201,101,Example\n"
RANKINGS = {
    "purpose": "swimmer_type_color_rankings",
    "items": [{"client_key": "a", "name": "Example", "id": "1"}],
    "swimmer_types": [{"id": "2", "item_keys": ["a"]}],
}
PATCH = {"sessions/1", "instructors/101"}
ROUTES = [
    "pick_file", "reset_file", "clear_file", "settings/use_db_instructors",
    "settings/deselected_session_ids", "generate", "generate_historical_pairings",
    "import_jackrabbit_pairings", "instructors/import", "instructors/import/preview",
    "instructors/import/apply", "instructors/import/undo", "swimmers/current",
    "rankings_editor/load", "rankings_editor/save", "reference_table/load",
    "reference_table/save", "instructor_style_color_editor/load",
    "instructor_style_color_editor/save", *sorted(PATCH),
]


@pytest.fixture
def services(tmp_path, monkeypatch):
    # Restore the process-wide DB path after using a seeded, disposable store.
    monkeypatch.setattr(db, "_db_path", None)
    services = _test_services(tmp_path)
    services.repository.apply_instructors_import(CSV, ["101"])
    services.repository.import_jackrabbit_pairings_csv(PAIRINGS)
    classes = tmp_path / "classes.csv"
    classes.write_text("class_id\n1\n", encoding="utf-8")
    services.state.settings["last_selected_files"]["classes"] = str(classes)
    services.state.settings["deselected_session_ids"] = [1]
    server.save_settings(services.state.settings, services.paths.settings_path)
    return services


@pytest.fixture
def guarded_client(services, tmp_path, monkeypatch):
    def snapshot():
        return (
            deepcopy(services.state.settings),
            services.state.generate_in_progress,
            services.state.last_generate_started_at,
            {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()},
        )

    before = snapshot()
    guarded = ("pick_csv_file_win32", "get_writable_setting_path", "create_generation_service", "save_settings")
    for name in guarded:
        monkeypatch.setattr(server, name, Mock(side_effect=AssertionError(name)))
    yield TestClient(server.create_app(services))
    for name in guarded:
        getattr(server, name).assert_not_called()
    assert snapshot() == before


def send(client, route, **options):
    method = "PATCH" if route in PATCH else "POST"
    return client.request(method, f"/api/{route}", **options)


@pytest.mark.parametrize("route", ROUTES)
def test_shape_and_media_type_checked_before_work(guarded_client, route):
    for raw in (b"{", b"null", b"[]", b'"synthetic-marker"', b"42", b"true", b"\xff", b"", b'{"x":NaN}'):
        response = send(guarded_client, route, content=raw, headers={"Content-Type": "application/json"})
        assert response.status_code == 400
        assert response.headers["cache-control"] == "no-store"
        assert response.json()["ok"] is False
        assert "JSON" in response.json()["error"]
        assert "synthetic-marker" not in response.text
        if route == "generate":
            assert response.json()["error_kind"] == "invalid_input"
    response = send(guarded_client, route, content="{}", headers={"Content-Type": "text/plain"})
    assert response.status_code == 415


@pytest.mark.parametrize(("route", "body", "field"), [
    ("pick_file", {"purpose": "classes", "selected_path": None}, "selected_path"),
    ("reset_file", {"purpose": {}}, "purpose"),
    ("clear_file", {}, "purpose"),
    ("settings/use_db_instructors", {"enabled": "false"}, "enabled"),
    ("settings/use_db_instructors", {}, "enabled"),
    ("settings/deselected_session_ids", {"ids": [1, False]}, "ids"),
    ("generate", {"assignment_choice": []}, "assignment_choice"),
    ("generate", {"assignment_choice": "synthetic-marker"}, "assignment_choice"),
    ("generate", {"assignment_fingerprint": False}, "assignment_fingerprint"),
    ("generate", {"history_source": "synthetic-marker"}, "history_source"),
    ("generate", {"selected_session_ids": [1, "2"]}, "selected_session_ids"),
    ("generate", {"selected_session_ids": [True]}, "selected_session_ids"),
    ("generate", {"selected_session_ids": {}}, "selected_session_ids"),
    ("generate", {"history_source": "database", "selected_session_ids": None}, "selected_session_ids"),
    ("generate_historical_pairings", {"session": 123}, "session"),
    ("sessions/1", {"label": None}, "label"),
    ("import_jackrabbit_pairings", {"csv": []}, "csv"),
    ("import_jackrabbit_pairings", {"csv": PAIRINGS, "label": {}}, "label"),
    ("import_jackrabbit_pairings", {"csv": PAIRINGS, "operator": 3}, "operator"),
    ("instructors/101", {"last_name": ["synthetic-marker"]}, "last_name"),
    ("instructors/101", {"can_teach_adults": "yes"}, "can_teach_adults"),
    ("instructors/101", {"is_team_captain": 2}, "is_team_captain"),
    ("instructors/101", {"primary_style_id": True}, "primary_style_id"),
    ("instructors/101", {"first_name": "Edited", "operator": []}, "operator"),
    ("instructors/import", {"path": []}, "path"),
    ("instructors/import/preview", {"csv": 5}, "csv"),
    ("instructors/import/apply", {"csv": {}, "accepted_ids": ["101"]}, "csv"),
    ("instructors/import/apply", {"csv": CSV, "accepted_ids": ["101", None]}, "accepted_ids"),
    ("instructors/import/apply", {"csv": CSV, "accepted_ids": [{"instructor_id": "101", "fields": "name"}]}, "accepted_ids"),
    ("instructors/import/apply", {"csv": CSV, "accepted_ids": [{"instructor_id": "101", "fields": [[]]}]}, "accepted_ids"),
    ("instructors/import/undo", {"history_id": True}, "history_id"),
    ("instructors/import/undo", {"history_id": None}, "history_id"),
    ("swimmers/current", {"swimmer_id": [], "version": "test", "changes": {"age": "8"}}, "swimmer_id"),
    ("swimmers/current", {"swimmer_id": "1", "version": {}, "changes": {"age": "8"}}, "version"),
    ("swimmers/current", {"swimmer_id": "1", "version": "test", "changes": {"age": []}}, "changes"),
    ("rankings_editor/load", {"purpose": []}, "purpose"),
    ("rankings_editor/save", {**RANKINGS, "items": [{"client_key": "a", "name": []}]}, "items"),
    ("rankings_editor/save", {**RANKINGS, "swimmer_types": [{"id": "1", "item_keys": [[]]}]}, "swimmer_types"),
    ("reference_table/load", {"purpose": {}}, "purpose"),
    ("reference_table/save", {"purpose": "personality_colors"}, "items"),
    ("reference_table/save", {"purpose": "personality_colors", "items": [None]}, "items"),
    ("reference_table/save", {"purpose": "personality_colors", "items": [{"fields": {"traits": []}}]}, "items"),
    ("instructor_style_color_editor/load", {"synthetic-marker": 1}, "field"),
    ("instructor_style_color_editor/save", {"updates": []}, "source_version"),
    ("instructor_style_color_editor/save", {"source_version": "x", "updates": [None]}, "updates"),
    ("instructor_style_color_editor/save",
     {"source_version": "x", "updates": [{"source_row_number": True}]}, "updates"),
    ("instructor_style_color_editor/save",
     {"source_version": "x", "updates": [{"source_row_number": 2, "can_teach_babies": 1}]}, "updates"),
    ("instructor_style_color_editor/save",
     {"source_version": "x", "updates": [{"source_row_number": 2, "synthetic-marker": 1}]}, "updates"),
    ("instructor_style_color_editor/save",
     {"source_version": "x", "updates": [{"source_row_number": 2}, {"source_row_number": 2}]}, "source_row_number"),
])
def test_invalid_fields_leave_state_unchanged(guarded_client, route, body, field):
    response = send(guarded_client, route, json=body)
    assert response.status_code == 400
    assert response.json()["ok"] is False
    assert field in response.json()["error"]
    assert "synthetic-marker" not in response.text


@pytest.mark.parametrize(("source", "ids"), [("csv", []), ("database", [1]), ("none", []), (None, None)])
def test_generation_hands_valid_options_to_service(services, monkeypatch, source, ids):
    service = Mock()
    service.generate.return_value = SimpleNamespace(status_code=200, job_id=None, payload={"ok": True})
    monkeypatch.setattr(server, "create_generation_service", lambda _: service)
    client = TestClient(server.create_app(services))
    body = {"selected_session_ids": ids}
    if source:
        body["history_source"] = source
    response = client.post("/api/generate", json=body)
    assert response.status_code == 200
    assert service.generate.call_args.args[0].get("history_source") == source
    assert service.generate.call_args.kwargs["selected_session_ids"] == ids


def test_host_and_token_checks_precede_json_validation(services):
    secured = replace(services, launch_auth=LaunchTokenAuth.configured("synthetic"))
    client = TestClient(server.create_app(secured))
    assert client.post("/api/pick_file", json=[]).status_code == 401
    blocked = client.post("/api/pick_file", json=[], headers={"Host": "outside.invalid"})
    assert blocked.status_code == 400
    assert blocked.json()["error"] == "Invalid request host"


def test_unexpected_import_failure_remains_server_error(services, monkeypatch):
    failure = Mock(side_effect=RuntimeError("synthetic failure"))
    monkeypatch.setattr(services.repository, "undo_instructors_import", failure)
    response = TestClient(server.create_app(services)).post("/api/instructors/import/undo", json={})
    assert response.status_code == 500
    assert "synthetic failure" not in response.text
    failure.assert_called_once_with(None)


def test_valid_editor_request_updates_only_selected_copy(services, tmp_path):
    source = tmp_path / "instructors.csv"
    source.write_text(CSV, encoding="utf-8")
    services.state.settings["last_selected_files"]["instructors"] = str(source)
    server.save_settings(services.state.settings, services.paths.settings_path)
    client = TestClient(server.create_app(services))
    editor = "/api/instructor_style_color_editor"
    loaded = client.post(f"{editor}/load", json={})
    assert loaded.status_code == 200
    update = {
        "source_row_number": loaded.json()["instructors"][0]["source_row_number"],
        "primary_color_id": 3, "can_teach_babies": True, "can_teach_adults": None,
    }
    body = {"source_version": loaded.json()["source_version"], "updates": [update]}
    response = client.post(f"{editor}/save", json=body)
    assert response.status_code == 200
    saved, = response.json()["instructors"]
    assert (saved["primary_color_id"], saved["can_teach_babies"], saved["can_teach_adults"]) == (3, True, None)
    assert "can_teach_babies" not in saved["missing_fields"] and "can_teach_adults" in saved["missing_fields"]
    stale = client.post(f"{editor}/save", json=body)
    assert stale.status_code == 400 and "changed" in stale.json()["error"]


def test_editor_requires_a_selected_file(services):
    services.state.settings["last_selected_files"]["instructors"] = ""
    response = TestClient(server.create_app(services)).post("/api/instructor_style_color_editor/load", json={})
    assert response.status_code == 400
    assert "Select an instructor file" in response.json()["error"]


def test_unexpected_body_read_failure_is_not_a_bad_request(services, monkeypatch):
    async def unavailable(_request):
        raise RuntimeError("synthetic transport failure")

    monkeypatch.setattr(server.Request, "body", unavailable)
    client = TestClient(server.create_app(services), raise_server_exceptions=False)
    assert client.post("/api/generate", json={}).status_code == 500
