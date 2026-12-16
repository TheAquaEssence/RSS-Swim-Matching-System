import csv
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from data_generation import generate_demo_matching


DEMO = generate_demo_matching.DEMO_DIR
INPUTS = ("classes", "swimmers", "instructors", "historical_pairings")
BOOKINGS = {
    "00201": ("00101", ""),
    "00202": ("00102", ""),
    "00203": ("00103", "00104"),
    "00204": ("00105", "00106"),
}


def _read(path):
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _generate(monkeypatch, directory, seed):
    monkeypatch.setattr(generate_demo_matching, "DEMO_DIR", directory)
    generate_demo_matching.main(seed=seed)
    return {key: (directory / f"{key}.csv").read_bytes() for key in INPUTS}


def test_demo_matching_seed_provenance(monkeypatch, tmp_path):
    original = _generate(monkeypatch, tmp_path / "first", 42)
    other = _generate(monkeypatch, tmp_path / "other", 43)
    assert original["instructors"] != other["instructors"]
    assert original["swimmers"] != other["swimmers"]
    assert _generate(monkeypatch, tmp_path / "repeat", 42) == original


def test_committed_demo_matches_documented_seed(monkeypatch, tmp_path):
    generated = _generate(monkeypatch, tmp_path / "matching", 42)
    for key, content in generated.items():
        # Allow Git's line-ending conversion on Windows checkouts.
        committed = (DEMO / f"{key}.csv").read_bytes()
        assert content.replace(b"\r\n", b"\n") == committed.replace(b"\r\n", b"\n")


def test_demo_has_fixed_bookings():
    rows = _read(DEMO / "classes.csv")
    assert all(row.get("instructor_id") == "" for row in rows)
    assert {(r["day_of_week"], r["start_time"], r["end_time"]) for r in rows} == {
        ("Wednesday", "18:30", "19:00")
    }
    assert len(rows) == len(BOOKINGS)
    assert {r["class_id"]: (r["swimmer_1_id"], r["swimmer_2_id"]) for r in rows} == BOOKINGS
    swimmers = _read(DEMO / "swimmers.csv")
    assert sorted(s["swimmer_id"] for s in swimmers) == sorted(
        sid for group in BOOKINGS.values() for sid in group if sid
    )
    profiles = {s["swimmer_id"]: s for s in swimmers}
    assert float(profiles["00101"]["age"]) < 2.5
    assert float(profiles["00102"]["age"]) >= 18
    assert profiles["00104"]["has_special_needs"] == "True"
    assert profiles["00106"]["swimmer_type_id"] == "8"
    for first, second in BOOKINGS.values():
        if second:
            a, b = profiles[first], profiles[second]
            assert abs(float(a["age"]) - float(b["age"])) <= 2
            assert abs(int(a["skill_level"]) - int(b["skill_level"])) <= 1


@pytest.mark.parametrize("reduced", [False, True], ids=["full", "reduced"])
def test_demo_matching_in_source_app(tmp_path, monkeypatch, reduced):
    monkeypatch.setenv("AQUA_APP_DATA_DIR", str(tmp_path / "app"))
    from backend import server
    from backend.tests.test_jackrabbit_bundle import _test_services

    # Keep the whole reduced example together as a separate synthetic demo.
    root = DEMO
    if reduced:
        root = tmp_path / "examples" / "demo" / "matching"
        shutil.copytree(DEMO, root)
    sources = {key: root / f"{key}.csv" for key in INPUTS}
    pool = _read(sources["instructors"])
    assert all(all(row.values()) for row in pool)
    if reduced:
        available = [row for row in pool if row["can_teach_adapted"] == "False"]
        assert len(available) == len(BOOKINGS) - 1
        with sources["instructors"].open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=pool[0].keys())
            writer.writeheader()
            writer.writerows(available)

    before = {key: path.read_bytes() for key, path in sources.items()}
    services = _test_services(tmp_path / "run")
    services.state.settings["use_db_instructors"] = False
    services.state.settings["last_selected_files"].update(
        {key: str(path) for key, path in sources.items()}
    )
    client = TestClient(server.create_app(services))
    response = client.post("/api/generate", json={})
    assert response.status_code == 200
    assert {key: path.read_bytes() for key, path in sources.items()} == before
    result = response.json()
    assert all(m["class_id"] for m in result["matches"])
    expected = {"00201": "1", "00202": "2", "00204": "00304"}
    if not reduced:
        expected["00203"] = "00303"
    matches = {m["class_id"]: m for m in result["matches"]}
    assert len(matches) == len(result["matches"])
    assert {cid: m["instructor_id"] for cid, m in matches.items()} == expected
    assert matches["00204"]["match_type"] == "continuity"
    assert "non_response_swimmer_type" in matches["00204"]["flag_codes"]
    pool_by_id = {row["instructor_id"]: row for row in _read(sources["instructors"])}
    assert pool_by_id[expected["00201"]]["can_teach_babies"] == "True"
    assert pool_by_id[expected["00202"]]["can_teach_adults"] == "True"
    if not reduced:
        assert pool_by_id[expected["00203"]]["can_teach_adapted"] == "True"
    for cid, match in matches.items():
        if match["type"] == "pair":
            assert (match["swimmer_1_id"], match["swimmer_2_id"]) == BOOKINGS[cid]
        else:
            assert (match["swimmer_id"], "") == BOOKINGS[cid]
    assert sorted(s["swimmer_id"] for s in result["unassigned"]) == (
        ["00103", "00104"] if reduced else []
    )
    assert all(s["reason"] for s in result["unassigned"])

    job = Path(services.state.last_job_dir)
    exported = _read(job / "classes_filled.csv")
    assert len(exported) == len(BOOKINGS)
    assert {r["class_id"]: (r["swimmer_1_id"], r["swimmer_2_id"]) for r in exported} == BOOKINGS
    for row in exported:
        assert row["instructor_id"] == expected.get(row["class_id"], "")
    assert (job / "matching_report.pdf").is_file()
