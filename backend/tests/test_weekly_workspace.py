"""Desktop weekly workflow through the authenticated application's route stack."""

import csv
import io
from copy import deepcopy

from fastapi.testclient import TestClient

from backend import server
from backend.tests.roster_support import _test_services
from backend.tests.test_weekly_pilot import week, HEADER

PROFILES = (
    "instructor_id,first_name,last_name,primary_color_id,secondary_color_id,primary_style_id,"
    "secondary_style_id,is_team_captain,can_teach_NL,can_teach_babies,can_teach_adults,can_teach_adapted\n"
    "00302,Robin,Coach,1,2,1,2,0,0,0,0,1\n"
)


def preview(client, *, saved=False, availability="00302,2026-09-07,16:00,17:00\n"):
    bundle = week([("Mon", "16:00", "16:30"), ("Tue", "16:00", "16:30"), ("Mon", "16:30", "17:00")])
    files = {"bundle": ("week.json", bundle), "availability": ("availability.csv", HEADER + availability)}
    if not saved:
        files["profiles"] = ("instructors.csv", PROFILES)
    return client.post("/api/weekly/preview", data={
        "monday": "2026-09-07", "choice": "reassign", "profileSource": "saved" if saved else "file",
    }, files=files)


def test_preview_generation_download_and_reopen_leave_single_slot_alone(tmp_path):
    services = _test_services(tmp_path)
    services.state.last_job_dir = "existing-result"
    settings = deepcopy(services.state.settings)
    client = TestClient(server.create_app(services))
    assert client.get("/api/weekly").json() == {}
    response = preview(client)
    assert response.status_code == 200, response.text
    report = response.json()
    assert [s["status"] for s in report["slots"]] == ["ready", "ready", "review"]
    base = "/api/weekly/" + report["id"]
    assert client.get(base + "/0.csv").status_code == 404
    assert client.post(base + "/run").json()["phase"] == "running"
    done = client.get("/api/weekly").json()
    assert done["phase"] == "finished"
    # Unconfirmed v1 Special Needs require adapted-qualified staff, which this pool has.
    assert [s["exported"] for s in done["slots"]] == [True, True, False]
    assert client.get(base + "/0.csv").status_code == 200
    assert client.get(base + "/2.csv").status_code == 404
    assert client.get(base + "/99.csv").status_code == 404
    assert client.post(base + "/run").status_code == 409
    assert services.state.last_job_dir == "existing-result"
    assert services.state.settings == settings
    assert not services.state.generate_in_progress
    assert not (services.paths.jobs_dir / "latest_result.json").exists()
    reopened = TestClient(server.create_app(services))
    assert reopened.get("/api/weekly").json()["id"] == report["id"]
    rows = list(csv.DictReader(io.StringIO(reopened.get(base + "/assignments.csv").text)))
    assert [row["class_id"] for row in rows] == ["00200", "00202"]
    assert all(row["date"] == "2026-09-07" and row["instructor_id"] == "00302" for row in rows)
    assert len(list(csv.DictReader(io.StringIO(reopened.get(base + "/summary.csv").text)))) == 3


def test_saved_profiles_and_invalid_availability_keep_previous_preview(tmp_path, monkeypatch):
    services = _test_services(tmp_path)
    monkeypatch.setattr(services.repository, "export_instructors_solver_csv", lambda: PROFILES)
    client = TestClient(server.create_app(services))
    first = preview(client, saved=True).json()
    assert first["saved"] and first["slots"][0]["available"] == 1
    assert preview(client, availability="001,2026-09-08,14:00,12:00\n").status_code == 400
    assert client.get("/api/weekly").json()["id"] == first["id"]
    services.state.generate_in_progress = True
    assert client.post("/api/weekly/" + first["id"] + "/run").status_code == 429


def test_v2_full_week_exports_match_each_supplied_slot_pool(tmp_path):
    client = TestClient(server.create_app(_test_services(tmp_path)))
    days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    bundle = week([(day, "16:00", "16:30") for day in days], version=2)
    profiles = PROFILES + "00301,Grace,Coach,1,2,1,2,0,0,0,0,1\n"
    pools = [(f"2026-09-{7+i:02}", "00302" if i % 2 == 0 else "00301") for i in range(7)]
    roster = HEADER + "".join(f"{coach},{day},16:00,16:30\n" for day, coach in pools)
    response = client.post("/api/weekly/preview", data={
        "monday": "2026-09-07", "choice": "reassign", "profileSource": "file",
    }, files={
        "bundle": ("week.json", bundle),
        "availability": ("availability.csv", roster),
        "profiles": ("instructors.csv", profiles),
    })
    assert response.status_code == 200, response.text
    base = "/api/weekly/" + response.json()["id"]
    assert client.post(base + "/run").json()["phase"] == "running"
    assert client.get("/api/weekly").json()["phase"] == "finished"

    def download(name):
        result = client.get(f"{base}/{name}.csv")
        assert result.status_code == 200, result.text
        return list(csv.DictReader(io.StringIO(result.text, newline="")))

    summary = download("summary")
    assert [(s["date"], s["status"], s["assigned_groups"]) for s in summary] == [
        (day, "complete", "1") for day, _ in pools
    ]
    combined = download("assignments")
    assert len(combined) == len(pools)
    for i, (day, coach) in enumerate(pools):
        booking, = download(i)
        assert combined[i] == {"date": day, **booking}
        assert booking["class_id"] == f"0020{i}"
        assert booking["swimmer_1_id"] == "00101"
        assert booking["swimmer_1_name"] == "Ada, Jr. Example"
        assert booking["instructor_id"] == coach
