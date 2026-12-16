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


@pytest.mark.parametrize(("field", "value"), [("age", "15.9"), ("skill_level", "2")])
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
