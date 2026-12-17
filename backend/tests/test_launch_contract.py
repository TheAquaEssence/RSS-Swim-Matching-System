from copy import deepcopy
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import start
from backend import server


def _services():
    return server.create_application_services(
        initial_settings=deepcopy(server.make_default_settings()),
        persist_settings=False,
    )


def test_explicit_port_flag_and_legacy_position_are_supported():
    assert start.parse_args(["--port", "9012", "--no-browser"]).port == 9012
    assert start.parse_args(["9013", "--nb"]).port == 9013
    assert start.parse_args(["--port", "0"]).port == 0


def test_duplicate_port_forms_are_rejected():
    with pytest.raises(SystemExit):
        start.parse_args(["9012", "--port", "9013"])


def test_readiness_tracks_application_lifespan():
    services = _services()
    application = server.create_app(services)

    assert TestClient(application).get("/api/ready").status_code == 503
    with TestClient(application) as client:
        response = client.get("/api/ready")
        assert response.status_code == 200
        assert response.json() == {"ok": True, "status": "ready"}
    assert services.state.ready is False


def test_application_shutdown_terminates_active_solver_processes():
    services = _services()
    application = server.create_app(services)

    with patch.object(server.solver_runner.ACTIVE_SOLVER_PROCESSES, "terminate_all") as terminate_all:
        with TestClient(application):
            pass

    terminate_all.assert_called_once_with(services.logger)


def test_launcher_binds_uvicorn_to_loopback(monkeypatch):
    monkeypatch.delenv("PORT", raising=False)
    with patch("backend.server.find_listen_port", return_value=9012), patch("uvicorn.run") as run:
        start.main(["--port", "9012", "--no-browser"])

    run.assert_called_once_with(
        server.app,
        host=server.LOOPBACK_HOST,
        port=9012,
        log_level="warning",
    )
    assert server.LOOPBACK_HOST == "127.0.0.1"


def test_default_source_launch_starts_electron_with_current_python(tmp_path, monkeypatch):
    monkeypatch.delenv("AQUA_LAUNCH_TOKEN", raising=False)
    monkeypatch.delenv("AQUA_PYTHON_EXECUTABLE", raising=False)
    with (
        patch("start.shutil.which", return_value="npm"),
        patch("start.Path.is_dir", return_value=True),
        patch("start.subprocess.call", return_value=0) as run,
        patch("uvicorn.run") as serve,
    ):
        assert start.main(["--data-dir", str(tmp_path)]) == 0
    serve.assert_not_called()
    assert run.call_args.args == (["npm", "start"],)
    assert run.call_args.kwargs["cwd"] == start.Path(start.__file__).resolve().parent / "desktop"
    env = run.call_args.kwargs["env"]
    assert env["AQUA_PYTHON_EXECUTABLE"] == start.sys.executable
    assert env["AQUA_USER_DATA"] == str(tmp_path.resolve())


def test_missing_electron_does_not_fall_back_to_browser(monkeypatch, capsys):
    monkeypatch.delenv("AQUA_LAUNCH_TOKEN", raising=False)
    with patch("start.shutil.which", return_value=None), patch("uvicorn.run") as serve:
        assert start.main([]) == 1
    assert "npm --prefix desktop ci" in capsys.readouterr().err
    serve.assert_not_called()


@pytest.mark.parametrize("mode", ["--dev-browser", "--no-browser", "--nb", "--port"])
def test_only_explicit_development_mode_opens_a_browser(monkeypatch, mode):
    monkeypatch.delenv("AQUA_LAUNCH_TOKEN", raising=False)
    with (
        patch("backend.server.find_listen_port", return_value=9012),
        patch("uvicorn.run") as serve,
        patch("start.threading.Timer") as timer,
    ):
        start.main([mode, "9012"] if mode == "--port" else [mode])
    serve.assert_called_once()
    if mode == "--dev-browser":
        timer.return_value.start.assert_called_once_with()
        assert timer.call_args.kwargs["args"] == ["http://127.0.0.1:9012/"]
    else:
        timer.assert_not_called()


def test_desktop_backend_cannot_be_started_as_a_browser_app(monkeypatch):
    monkeypatch.setattr(start.sys, "frozen", True, raising=False)
    monkeypatch.delenv("AQUA_LAUNCH_TOKEN", raising=False)
    with patch("uvicorn.run") as serve, patch("start.launch_desktop") as desktop:
        assert start.main([]) == 2
        assert start.main(["--no-browser"]) == 2
        assert start.main(["--dev-browser"]) == 2
        monkeypatch.setenv("AQUA_LAUNCH_TOKEN", "synthetic-launch")
        assert start.main(["--dev-browser"]) == 2
        serve.assert_not_called()
        start.main(["--no-browser", "--port", "9012"])
        serve.assert_called_once()
        desktop.assert_not_called()
