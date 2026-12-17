"""Swallowed exceptions log operation and type only, never their contents."""

import builtins
import json
import logging
import subprocess
import sys
from types import ModuleType
from unittest.mock import Mock

import pytest

import backend.server as server
from backend.services.generation_service import GenerationService
from core.aqua_logging import JsonEventFormatter

from .test_generation_service import _dependencies

PRIVATE = r"C:\Users\Jane Example\swimmers.csv"


class _Capture(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.DEBUG)
        self.setFormatter(JsonEventFormatter())
        self.lines = []

    def emit(self, record):
        self.lines.append(self.format(record))


@pytest.fixture
def log():
    logger = logging.Logger("swallowed-exception-test", logging.DEBUG)
    logger.addHandler(_Capture())
    return logger


def _events(logger):
    lines = logger.handlers[0].lines
    assert all("Jane" not in line and "swimmers.csv" not in line for line in lines)
    events = [json.loads(line) for line in lines]
    for event in events:
        assert event["level"] == "DEBUG"
        assert not {"exception", "stacktrace"} & event.keys()
    return [(event["event"], event["exception_type"]) for event in events]


def _break_imports(monkeypatch, broken):
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name in broken:
            raise broken[name]
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)


def test_tkinter_picker_failure_is_logged_and_still_falls_back(log, monkeypatch):
    monkeypatch.setattr(server, "get_logger", lambda: log)
    # A working stand-in for the Windows fallback that the user cancels.
    ctypes = Mock()
    ctypes.Structure = type("Structure", (), {})
    ctypes.sizeof.return_value = 0
    ctypes.windll.comdlg32.GetOpenFileNameW.return_value = 0
    wintypes = ModuleType("ctypes.wintypes")
    wintypes.HWND = wintypes.HINSTANCE = object
    ctypes.wintypes = wintypes
    monkeypatch.setitem(sys.modules, "ctypes", ctypes)
    monkeypatch.setitem(sys.modules, "ctypes.wintypes", wintypes)
    _break_imports(monkeypatch, {"tkinter": OSError(PRIVATE)})

    assert server._pick_csv_file_on_thread() == ""

    ctypes.windll.comdlg32.GetOpenFileNameW.assert_called_once()
    assert _events(log) == [("file_picker_tkinter_failed", "OSError")]


def test_windows_picker_failure_is_logged_and_returns_empty(log, monkeypatch):
    monkeypatch.setattr(server, "get_logger", lambda: log)
    _break_imports(monkeypatch, {"tkinter": ImportError(PRIVATE), "ctypes": OSError(PRIVATE)})

    assert server._pick_csv_file_on_thread() == ""

    assert _events(log) == [
        ("file_picker_tkinter_failed", "Exception"),
        ("file_picker_win32_failed", "OSError"),
    ]


@pytest.mark.parametrize(
    ("failure", "logged_type"),
    [
        (OSError(PRIVATE), "OSError"),
        (subprocess.TimeoutExpired([PRIVATE], 30, output=PRIVATE), "Exception"),
    ],
)
def test_profile_generation_failure_is_logged_and_swallowed(log, tmp_path, monkeypatch, failure, logged_type):
    deps = _dependencies(tmp_path, run_solver=Mock())
    object.__setattr__(deps, "logger", log)
    monkeypatch.setattr(subprocess, "run", Mock(side_effect=failure))

    assert GenerationService(deps)._ensure_profiles(tmp_path / "request.json", tmp_path) is None

    assert _events(log) == [("profile_generation_failed", logged_type)]
