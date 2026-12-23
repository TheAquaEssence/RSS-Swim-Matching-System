"""Import details belong in operator responses, never in diagnostic records."""

import json
import subprocess
from dataclasses import replace
from functools import partial
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from backend import server
from backend.services import generation_service, solver_runner
from backend.services.generation_service import GenerationService
from backend.tests.generate_support import make_generate_env
from backend.tests.test_generation_service import _dependencies, _settings
from core import aqua_logging


NAME = "SyntheticNameMarker"
NOTES = "SyntheticNotesMarker"
NEEDS = "SyntheticNeedsMarker"
DETAIL = f"Notes: {NOTES}\nSpecial Needs: {NEEDS} ({NAME})"


@pytest.fixture
def diagnostics(tmp_path, monkeypatch, capsys):
    # Keep the application logger and its handlers intact across tests.
    monkeypatch.setattr(aqua_logging, "_CONFIGURED_LOGGERS", {})
    logger = aqua_logging.configure_component_logger("test.imports", log_root=tmp_path)
    monkeypatch.setattr(server, "_logger", logger)

    def read():
        records = [
            json.loads(line)
            for path in (tmp_path / "test.imports").glob("*.jsonl*")
            for line in path.read_text(encoding="utf-8").splitlines()
        ]
        console = capsys.readouterr()
        output = json.dumps(records) + console.err + console.out
        assert not any(marker in output for marker in (NAME, NOTES, NEEDS))
        return records

    yield read
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()


def _partner_settings(tmp_path):
    students = tmp_path / "students.csv"
    students.write_text(
        "Student ID,Student First Name,Student Last Name,Status,Age,Family,Notes,Special Needs\n"
        f"001,{NAME},Test,Active,,F,{NOTES},{NEEDS}\n",
        encoding="utf-8",
    )
    settings = _settings()
    settings["last_selected_files"]["swimmers"] = str(students)
    return settings


def _successful_solver(_solver, _request, result_path):
    result_path.write_text('{"ok": true}', encoding="utf-8")
    (result_path.parent / "profiles.json").write_text("{}", encoding="utf-8")


def test_partner_warnings_keep_corrections_in_response_only(tmp_path, diagnostics):
    deps = replace(_dependencies(tmp_path, run_solver=_successful_solver), logger=server.get_logger())
    result = GenerationService(deps).generate(_partner_settings(tmp_path), request_id="req_import")

    assert result.status_code == 200
    warnings = result.payload["warnings"]
    assert any(NAME in warning and "age unknown" in warning for warning in warnings)
    records = diagnostics()
    warning, = [record for record in records if record["level"] == "WARNING"]
    assert warning["event"] == "partner_import_warnings"
    assert warning["input_kind"] == "swimmers"
    assert warning["warning_count"] == len(warnings)
    assert warning["job_id"] == result.job_id
    assert warning["request_id"] == "req_import"


def test_import_failure_identifies_correction_without_logging_values(tmp_path, monkeypatch, diagnostics):
    deps = replace(_dependencies(tmp_path, run_solver=_successful_solver), logger=server.get_logger())
    monkeypatch.setattr(generation_service, "import_students", Mock(side_effect=ValueError(DETAIL)))
    result = GenerationService(deps).generate(_partner_settings(tmp_path))

    assert result.status_code == 400
    assert "swimmers" in result.payload["error"] and DETAIL in result.payload["error"]
    records = diagnostics()
    failures = [record for record in records if record["event"] == "partner_import_failed"]
    assert len(failures) == 1
    failure = failures[0]
    assert failure["job_id"] == result.job_id
    assert failure["input_kind"] == "swimmers"
    assert failure["exception_type"] == "ValueError"


def test_database_fallback_keeps_exception_detail_local(tmp_path, diagnostics):
    deps = replace(
        _dependencies(tmp_path, run_solver=_successful_solver),
        logger=server.get_logger(),
        db_count_instructors=Mock(side_effect=RuntimeError(DETAIL)),
    )
    result = GenerationService(deps).generate(dict(_settings(), use_db_instructors=True))

    assert result.status_code == 200
    assert DETAIL in result.payload["warnings"][0]
    records = diagnostics()
    assert any(record["level"] == "WARNING" and record["job_id"] == result.job_id for record in records)


@pytest.mark.parametrize("timeout", [False, True])
def test_worker_output_stays_out_of_failure_logs(tmp_path, monkeypatch, diagnostics, timeout):
    logger = server.get_logger()
    deps = replace(
        _dependencies(tmp_path, run_solver=partial(solver_runner.run_solver, logger=logger)),
        logger=logger,
    )
    process = Mock(returncode=1)
    output = (NOTES.encode(), NEEDS.encode())
    process.communicate.side_effect = [subprocess.TimeoutExpired("solver", 1), output] if timeout else [output]
    monkeypatch.setattr(solver_runner.subprocess, "Popen", Mock(return_value=process))
    result = GenerationService(deps).generate(_settings())

    assert result.payload["error_kind"] == ("solver_timeout" if timeout else "solver_failed")
    records = diagnostics()
    event = "solver_subprocess_timeout" if timeout else "solver_subprocess_failed"
    failed = next(record for record in records if record["event"] == event)
    assert failed["job_id"] == result.job_id
    assert "subprocess_output_tail" not in failed


def test_result_read_failure_does_not_log_exception_text(diagnostics):
    result_path = Mock()
    result_path.read_text.side_effect = OSError(DETAIL)
    with pytest.raises(RuntimeError, match="Failed to read result"):
        solver_runner.read_solver_result(result_path, server.get_logger())
    assert diagnostics()[0]["event"] == "solver_result_read_failed"


def test_unexpected_generation_error_keeps_request_correlation(tmp_path, monkeypatch, diagnostics):
    _, _, settings = make_generate_env(tmp_path)
    services = server.create_application_services(initial_settings=settings, persist_settings=False)
    monkeypatch.setattr(server, "save_settings", Mock())
    monkeypatch.setattr(GenerationService, "generate", Mock(side_effect=RuntimeError(DETAIL)))
    with TestClient(server.create_app(services), raise_server_exceptions=False) as client:
        response = client.post("/api/generate")

    assert response.status_code == 500
    records = diagnostics()
    started = next(record for record in records if record["event"] == "request_started")
    failed = next(record for record in records if record["event"] == "request_failed")
    assert failed["request_id"] == started["request_id"]
    assert failed["exception_type"] == "RuntimeError"
