"""Exercise the packaged smoke requests against the real source backend."""

from importlib.util import module_from_spec, spec_from_file_location
import sys
from pathlib import Path

import pytest

from backend.process_harness import BackendProcessHarness


ROOT = Path(__file__).resolve().parents[2]
_spec = spec_from_file_location("aqua_smoke_contract", ROOT / "packaging/smoke/packaged_smoke.py")
smoke = module_from_spec(_spec)
sys.modules[_spec.name] = smoke
_spec.loader.exec_module(smoke)


def test_source_app_runs_the_packaged_assignment_workflow(tmp_path):
    with BackendProcessHarness(tmp_path / "app-data", repository_root=ROOT) as harness:
        report = smoke.SmokeReport()
        smoke.run_assignment_workflow(harness, tmp_path, report)
    assert report.match_count == 2
    assert report.unassigned_count == 0


@pytest.mark.parametrize(("changed", "message"), [
    ("match class ID", "missing its class_id"),
    ("match pair member", "match: wrong booked members"),
    ("CSV class ID", "CSV export: missing or duplicate class_id"),
    ("CSV pair member", "CSV export: wrong booked members"),
    ("CSV instructor", "unexpected instructor"),
])
def test_assignment_comparison_rejects_corruption_with_equal_counts(changed, message):
    source = (b"class_id,swimmer_1_id,swimmer_2_id,instructor_id\n"
              b"001,0101,0102,\n002,0103,,\n")
    export = (b"class_id,swimmer_1_id,swimmer_2_id,instructor_id\n"
              b"001,0101,0102,0202\n002,0103,,0201\n")
    expected = {"001": "0202", "002": "0201"}
    pair = {"class_id": "001", "type": "pair", "instructor_id": "0202",
            "swimmer_1_id": "0101", "swimmer_2_id": "0102"}
    individual = {"class_id": "002", "type": "individual", "instructor_id": "0201", "swimmer_id": "0103"}
    result = {"ok": True, "matches": [pair, individual], "unassigned": []}
    smoke.verify_assignment_result(source, expected, result, export)

    if changed == "match class ID":
        pair.pop("class_id")
    elif changed == "match pair member":
        pair["swimmer_2_id"] = "0103"
    elif changed == "CSV class ID":
        export = export.replace(b"001,0101", b",0101")
    elif changed == "CSV pair member":
        export = export.replace(b",0102,", b",0103,")
    else:
        export = export.replace(b",0202\n", b",0201\n")
    with pytest.raises(smoke.SmokeFailure, match=message):
        smoke.verify_assignment_result(source, expected, result, export)
