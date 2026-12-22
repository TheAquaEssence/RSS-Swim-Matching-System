"""The flow default and its CP-SAT rollback through the app and isolated worker."""

import json
import shutil
import subprocess
import sys

import pytest

from backend import server
from backend.tests.test_synthetic_acceptance import _run, inputs  # noqa: F401 (fixture)
from data_generation.reconcile_fixed_roster import reconcile
from solvers.python_cpsat.engine.config import CPSAT


def _replay(job, target, optimizer):
    """Run a saved request in a fresh worker process, as the app does."""
    shutil.copytree(job, target)
    path = target / "request.json"
    request = json.loads(path.read_text(encoding="utf-8"))
    request["config"]["fixed_optimizer"] = optimizer
    path.write_text(json.dumps(request), encoding="utf-8")
    (target / "result.json").unlink()
    subprocess.run([sys.executable, "-m", "backend.solver_worker", str(path), str(target / "result.json")],
                   cwd=server.APP_ROOT, check=True, capture_output=True, timeout=120)
    result = json.loads((target / "result.json").read_text(encoding="utf-8"))
    assert result.pop("ok"), result
    result.pop("result_files")
    return result, (target / "classes_filled.csv").read_bytes()


def _decisions(result):
    return [(m["class_id"], m["match_type"], m["compatibility_score"], m["flag_codes"],
             m.get("num_sessions"), m.get("shortage")) for m in result["matches"]]


def test_flow_is_the_default():
    assert CPSAT["fixed_optimizer"] == "flow"


@pytest.mark.parametrize("inputs", [None, "competing_assignment"], indirect=True)
def test_rollback_reproduces_results_and_downloads(inputs, tmp_path):  # noqa: F811
    job, _, _ = _run(inputs)
    first = _replay(job, tmp_path / "flow", "flow")
    assert first == _replay(job, tmp_path / "again", "flow")
    rollback = _replay(job, tmp_path / "rollback", "cp_sat")
    # Two coaches tie exactly for one booking in the second dataset, so compare
    # every decision and value rather than which equal coach was chosen.
    assert first[0]["summary"] == rollback[0]["summary"]
    assert first[0]["unassigned"] == rollback[0]["unassigned"]
    assert _decisions(first[0]) == _decisions(rollback[0])
    saved = json.loads((job / "result.json").read_text(encoding="utf-8"))
    assert saved["matches"] == first[0]["matches"]
    for name in ("flow", "rollback"):
        reconcile(inputs, tmp_path / name)
