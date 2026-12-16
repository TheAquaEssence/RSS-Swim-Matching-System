"""Interrupted synthetic bundle imports must leave a coherent selection."""

from copy import deepcopy
import json
import sqlite3
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from backend import server
from backend.tests.test_jackrabbit_bundle import (
    _post_bundle,
    _test_services,
    make_bundle,
)


@pytest.mark.parametrize("failure", ["files", "instructors", "history", "settings"])
def test_bundle_retry_after_failure(tmp_path, failure):
    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services), raise_server_exceptions=False)
    repo = services.repository
    before = deepcopy(services.state.settings)
    server.save_settings(before, services.paths.settings_path)
    original = Path.write_text

    def fail_write(path, *args, **kwargs):
        if path.name == "instructors.csv":
            raise OSError("synthetic staging failure")
        return original(path, *args, **kwargs)

    injection = {
        "files": patch.object(Path, "write_text", fail_write),
        "instructors": patch.object(
            repo, "apply_instructors_import", side_effect=sqlite3.OperationalError()
        ),
        "history": patch.object(
            repo,
            "import_jackrabbit_pairings_csv",
            side_effect=sqlite3.OperationalError(),
        ),
        "settings": patch.object(
            server, "save_settings", side_effect=OSError("synthetic failure")
        ),
    }
    with injection[failure]:
        response = _post_bundle(client, make_bundle())
    assert response.status_code == 500 and response.headers["content-type"].startswith(
        "application/json"
    )
    assert services.state.settings == before
    assert json.loads(services.paths.settings_path.read_text()) == before
    assert repo.count_instructors() == 0
    assert repo.list_sessions_with_counts() == []
    assert not list((tmp_path / "data/imports").glob("jackrabbit_*"))
    restarted = server.create_application_services(paths=services.paths)
    assert (
        restarted.state.settings["last_selected_files"] == before["last_selected_files"]
    )
    client = TestClient(server.create_app(restarted))
    assert _post_bundle(client, make_bundle()).status_code == 200
    assert _post_bundle(client, make_bundle()).status_code == 200
    assert restarted.repository.count_instructors() == 2
    assert [
        row["pairing_count"] for row in restarted.repository.list_sessions_with_counts()
    ] == [1]


def test_restart_undoes_settings_replace_before_database_commit(tmp_path):
    services = _test_services(tmp_path)
    original = deepcopy(services.state.settings)
    prior = tmp_path / "previous.csv"
    prior.write_text("class_id\n01\n")
    original["last_selected_files"]["classes"] = str(prior)
    server.save_settings(original, services.paths.settings_path)
    candidate = deepcopy(original)
    candidate["last_selected_files"]["classes"] = str(tmp_path / "unfinished.csv")

    def interrupt(settings):
        server.save_settings(settings, services.paths.settings_path)
        raise SystemExit("interrupted between replacement and commit")

    with pytest.raises(SystemExit):
        with services.repository.bundle_transaction(
            original, candidate, interrupt
        ) as con:
            services.repository.import_jackrabbit_pairings_csv(
                "swimmer_id,instructor_id,session\n001,012,Past\n", connection=con
            )
    assert server.load_settings(services.paths.settings_path)["last_selected_files"][
        "classes"
    ] != str(prior)
    restarted = server.create_application_services(paths=services.paths)
    assert restarted.state.settings["last_selected_files"]["classes"] == str(prior)
    assert restarted.repository.list_sessions_with_counts() == []
    assert prior.read_text() == "class_id\n01\n"
