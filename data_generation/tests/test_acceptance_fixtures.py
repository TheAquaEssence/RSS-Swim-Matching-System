"""Synthetic source and report integrity checks independent of the demo."""

import csv

import pytest


def _rows(path):
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_reproducible_new_directory_only(tmp_path):
    from data_generation.acceptance_fixtures import generate

    def snapshot(directory):
        return {p.relative_to(directory): p.read_bytes() for p in directory.rglob("*") if p.is_file()}

    first, second = tmp_path / "first", tmp_path / "second"
    generate(first, seed=11)
    generate(second, seed=11)
    original = snapshot(first)
    assert snapshot(second) == original
    with pytest.raises(FileExistsError):
        generate(first, seed=22)
    assert snapshot(first) == original


def test_raw_needs_capture_and_request_are_distinct(tmp_path):
    from data_generation.acceptance_fixtures import generate

    root = tmp_path / "inputs"
    generate(root)
    raw = {r["Student ID"]: r for r in _rows(root / "raw/students.csv")}
    normalized = {r["swimmer_id"]: r for r in _rows(root / "swimmers.csv")}
    assert raw["0102"]["Special Needs"] == normalized["0102"]["special_needs_details"]
    assert raw["0102"]["Special Needs"] and normalized["0102"]["has_special_needs"] == "1"
    assert raw["0102"]["Notes"] == normalized["0102"]["notes"] == "prefer Coach I0201"
    assert raw["0101"]["Special Needs"] == "" and normalized["0101"]["has_special_needs"] == "0"
    assert normalized["0110"]["has_special_needs"] == ""
    missing = _rows(root / "raw/students_without_needs.csv")
    assert "Special Needs" not in missing[0]
    assert {r["Student ID"] for r in missing} == {"0110"}
    assert "0110" not in raw
    assert normalized["0105"]["swimmer_type_id"] == "8"


@pytest.mark.parametrize(("field", "value"), [("skill_level", "1"), ("skill_level", "2")])
def test_reject_invalid_pair_even_if_unassigned(tmp_path, field, value):
    from data_generation.acceptance_fixtures import generate
    from data_generation.reconcile_fixed_roster import validate_source

    root = tmp_path / "inputs"
    generate(root)
    path = root / "swimmers.csv"
    validate_source(root)
    rows = _rows(path)
    next(r for r in rows if r["swimmer_id"] == "0111")[field] = value
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    with pytest.raises(ValueError, match="pair"):
        validate_source(root)


def test_pdf_reason_split_across_pages_is_reconciled(tmp_path):
    from types import SimpleNamespace

    from data_generation.reconcile_fixed_roster import _check_pdf, _pdf_cells
    from solvers.python_cpsat.engine.pdf_report import generate_pdf_report

    classes = ", ".join(f"{index:03d} (newly matched)" for index in range(1, 151))
    reason = f"All eligible instructors are assigned elsewhere. Competing classes: {classes}."
    swimmers = [
        SimpleNamespace(swimmer_id=sid, name=f"S{sid} Sample", skill_level=4, age=8.0, has_special_needs=False)
        for sid in ("0111", "0112")
    ]
    path = tmp_path / "report.pdf"
    generate_pdf_report(str(path), [], swimmers, 0, 0, {"008": object()},
                        unassigned_diagnostics={s.swimmer_id: {"reason": reason} for s in swimmers})

    cells = _pdf_cells(path)
    review = cells[cells.index("Unassigned Swimmers", cells.index("Match Assignments")):]
    assert review.count("Reason / Review") > 2  # The table header repeats on a later page.
    _check_pdf(path, [], {s.name: reason for s in swimmers}, 1)
    with pytest.raises(ValueError, match="PDF reason differs"):
        _check_pdf(path, [], {s.name: reason.replace("150", "151") for s in swimmers}, 1)
