"""Authenticated preview, isolated static roots and clean restart with one profile."""

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from backend import server
from backend.launch_auth import LAUNCH_TOKEN_HEADER

AUTH = {LAUNCH_TOKEN_HEADER: "test-capability"}
FILES = {
    "index.html": "<title>Matching preview</title>",
    "assets/renderer.js": "void 0;",
    "assets/renderer.css": "body { margin: 0; }",
}


@pytest.fixture
def build(tmp_path):
    root = tmp_path / "renderer" / "dist"
    (root / "assets").mkdir(parents=True)
    for name, text in FILES.items():
        (root / name).write_text(text, encoding="utf-8")
    (root / "private.js").write_text("unexpected", encoding="utf-8")
    return root


def _services(tmp_path, token="test-capability"):
    profile = tmp_path / "profile"
    paths = replace(
        server.DEFAULT_BACKEND_PATHS,
        app_root=tmp_path,
        app_data_root=profile,
        settings_path=profile / "settings" / "user_settings.json",
        database_path=profile / "data" / "aqua_essence.db",
        jobs_dir=profile / "jobs",
    )
    return server.create_application_services(paths=paths, launch_token=token)


def test_preview_requires_desktop_auth(tmp_path, build):
    with pytest.raises(RuntimeError, match="authenticated"):
        server.create_app(_services(tmp_path, token=""), react_renderer=True)


def test_preview_assets_use_same_host_token_and_security_headers(tmp_path, build):
    with TestClient(server.create_app(_services(tmp_path), react_renderer=True)) as client:
        assert client.get("/api/ready").status_code == 200
        for name, text in FILES.items():
            url = "/" + name
            assert client.get(url).status_code == 401
            assert client.get(url, headers={**AUTH, "Host": "example.org"}).status_code == 400
            response = client.get(url, headers=AUTH)
            assert response.text == text
            assert "script-src 'self';" in response.headers["content-security-policy"]
            assert response.headers["x-content-type-options"] == "nosniff"
            cache = "no-store" if name.endswith("html") else "no-cache"
            assert response.headers["cache-control"] == cache
        assert client.get("/", headers=AUTH).text == FILES["index.html"]
        for path in ("/private.js", "/app.js", "/src/main.tsx", "/assets/%2e%2e/private.js"):
            assert client.get(path, headers=AUTH).status_code == 404
        for path in ("/xai/", "/xai/static/dashboard.js", "/shared/ui_utils.js",
                     "/styles/workspace.css", "/vendor/fonts/fonts.css"):
            assert client.get(path, headers=AUTH).status_code == 200
        assert client.post("/api/heartbeat").status_code == 401
        assert client.post("/api/heartbeat", headers=AUTH).json() == {"ok": True}


@pytest.mark.parametrize("name", FILES)
def test_missing_build_fails_before_ready_and_legacy_restart_uses_same_settings(tmp_path, build, name):
    legacy = _services(tmp_path)
    with TestClient(server.create_app(legacy)) as client:
        legacy.state.settings["deselected_session_ids"] = [5]
        server.save_settings(legacy.state.settings, legacy.paths.settings_path)
        assert "app.js" in client.get("/?renderer=react", headers=AUTH).text
        assert client.get("/assets/renderer.js", headers=AUTH).status_code == 404
    services = _services(tmp_path)
    assert services.state.settings["deselected_session_ids"] == [5]
    settings = services.paths.settings_path
    before = settings.read_bytes()
    with TestClient(server.create_app(services, react_renderer=True)) as client:
        (build / name).unlink()
        assert client.get("/" + name, headers=AUTH).text == FILES[name]
        assert client.get("/?renderer=legacy", headers=AUTH).text == FILES["index.html"]

    with pytest.raises(RuntimeError, match="missing or incomplete"):
        server.create_app(_services(tmp_path), react_renderer=True)
    with TestClient(server.create_app(_services(tmp_path))) as client:
        assert "app.js" in client.get("/", headers=AUTH).text
        assert settings.read_bytes() == before
