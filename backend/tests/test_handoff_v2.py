"""An independent exporter build, consumed only via its versioned file."""
import csv
import io
from pathlib import Path

from fastapi.testclient import TestClient

from backend import server
from backend.jackrabbit_bundle import PAIRINGS_FILE, parse_jackrabbit_bundle
from backend.tests.roster_support import _post_bundle, _test_services, complete_profile
from data_generation.reconcile_fixed_roster import _pdf_cells


def test_builder_handoff(tmp_path):
    raw = (Path(__file__).parent / "fixtures/synthetic_handoff_v2.json").read_bytes()
    bundle = parse_jackrabbit_bundle(raw)
    links = list(csv.DictReader(io.StringIO(bundle.files[PAIRINGS_FILE])))
    assert [r["status"] for r in links] == ["active"] * 2 + ["archived"] * 3
    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services))
    for _ in range(2):
        response = _post_bundle(client, raw)
        assert response.status_code == 200, response.text
        db_rows = list(csv.DictReader(io.StringIO(services.repository.load_historical_pairings_csv())))
        # Archived links are kept for review. They are never selected as this run's history file.
        assert not services.state.settings["last_selected_files"]["historical_pairings"]
        assert len({row["class_id"] for row in db_rows}) == 3
        assert all(r["evidence"] == "enrollment" and not r["num_sessions"] for r in db_rows)
    complete_profile(client, "00301", adapted=0)
    complete_profile(client, "00302")
    result = client.post("/api/generate", json={"assignment_choice": "reassign", "history_source": "none",
                                                 "selected_session_ids": []})
    assert result.status_code == 200, result.text
    job = Path(services.state.last_job_dir)
    with (job / "classes_filled.csv").open(newline="", encoding="utf-8") as source:
        row, = csv.DictReader(source)
    assert [row[k] for k in ("class_id", "swimmer_1_id", "swimmer_2_id", "instructor_id")] == [
        "00201", "00101", "00102", "00302"]
    cells = _pdf_cells(job / "matching_report.pdf")
    assert cells.count("00201") == 1
    assert "Robin Coach" in cells and "Ada, Jr. Example, Second Synthetic Example" in " ".join(cells)
