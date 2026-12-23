"""Slot selection and explicit completion of saved instructor profiles."""

import csv
from pathlib import Path
from unittest.mock import Mock

import pytest

from backend.jackrabbit_bundle import STAFF_FILE
from backend.tests.roster_support import (
    _csv_text, _post_bundle, _test_services, make_bundle, ready_run,
)


HEADER = (
    "instructor_id,first_name,last_name,primary_color_id,secondary_color_id,"
    "primary_style_id,secondary_style_id,can_teach_babies,can_teach_adults,"
    "can_teach_adapted,used_default_profile,profile_source\n"
)
PROFILE = "00301,Example,Coach,3,4,5,6,1,1,1,0,0\n"
STAFF = "Staff ID,Name,Status,Position\n00301,Fresh Identity,Active,Instructor\n"


def select(services, tmp_path, text, *, database=True):
    path = tmp_path / "pool.csv"
    path.write_text(text, encoding="utf-8")
    services.state.settings["last_selected_files"]["instructors"] = str(path)
    services.state.settings["use_db_instructors"] = database
    return path


def generate(client, choice="reassign"):
    return client.post("/api/generate", json={"assignment_choice": choice})


def test_only_selected_saved_profiles_reach_the_worker(tmp_path, monkeypatch):
    services, client, _ = ready_run(tmp_path, monkeypatch)
    pool = select(services, tmp_path, "instructor_id\n00302\n302\n")
    result = generate(client)
    assert result.status_code == 200
    assert [m["instructor_id"] for m in result.json()["matches"]] == ["00302"]
    assert [i["instructor_id"] for i in result.json()["incomplete_instructors"]] == ["302"]
    with (Path(services.state.last_job_dir) / "instructors_db.csv").open() as handle:
        rows = list(csv.DictReader(handle))
    assert [r["instructor_id"] for r in rows] == ["00302", "302"]
    assert rows[0]["primary_style_id"] == "1"
    assert pool.read_text() == "instructor_id\n00302\n302\n"
    assert generate(client, "keep").status_code == 400


def test_supplied_profile_serves_an_unsaved_instructor_without_saving_it(tmp_path, monkeypatch):
    services, client, _ = ready_run(tmp_path, monkeypatch)
    select(services, tmp_path, HEADER + PROFILE.replace("00301", "00099"))
    result = generate(client)
    assert result.status_code == 200
    assert [m["instructor_id"] for m in result.json()["matches"]] == ["00099"]
    assert services.repository.get_instructor("00099") is None
    select(services, tmp_path, "instructor_id\n00099\n")
    result = generate(client)
    assert result.json()["matches"] == []
    assert result.json()["incomplete_instructors"][0]["instructor_id"] == "00099"
    with (Path(services.state.last_job_dir) / "classes_filled.csv").open() as handle:
        row, = csv.DictReader(handle)
    assert (row["class_id"], row["swimmer_1_id"], row["swimmer_2_id"]) == ("00201", "00101", "00102")
    assert row["instructor_id"] == ""


def test_empty_database_uses_only_the_supplied_profile_evidence(tmp_path, monkeypatch):
    services, client, _ = ready_run(tmp_path, monkeypatch)
    services.repository.undo_instructors_import()
    select(services, tmp_path, HEADER + PROFILE)
    assert generate(client, "keep").json()["matches"][0]["instructor_id"] == "00301"
    select(services, tmp_path, "instructor_id\n00301\n")
    assert generate(client, "keep").status_code == 400
    result = generate(client)
    assert result.status_code == 200
    assert result.json()["matches"] == []
    assert len(result.json()["unassigned"]) == 2
    assert any("empty" in w.lower() for w in result.json()["warnings"])


def test_unavailable_database_stops_before_matching(tmp_path, monkeypatch):
    services, client, _ = ready_run(tmp_path, monkeypatch)
    select(services, tmp_path, HEADER + PROFILE)
    monkeypatch.setattr(services.repository, "export_instructors_solver_csv", Mock(side_effect=OSError("private")))
    result = generate(client)
    assert result.status_code == 400
    assert "saved profiles" in result.json()["error"]
    assert "private" not in result.json()["error"]


@pytest.mark.parametrize("rows", ["00301\n 00301\n", '""\n', "00301,00302\n"])
def test_ambiguous_selection_rejected(tmp_path, monkeypatch, rows):
    services, client, _ = ready_run(tmp_path, monkeypatch)
    select(services, tmp_path, "instructor_id\n" + rows)
    assert generate(client).status_code == 400


def test_empty_selection_has_no_assignments_and_warns(tmp_path, monkeypatch):
    services, client, _ = ready_run(tmp_path, monkeypatch)
    select(services, tmp_path, "instructor_id\n")
    result = generate(client)
    assert result.status_code == 200
    assert result.json()["matches"] == []
    assert len(result.json()["unassigned"]) == 2
    assert any("pool" in w.lower() for w in result.json().get("warnings", []))


def test_absent_selection_does_not_revert_to_defaults(tmp_path, monkeypatch):
    services, client, _ = ready_run(tmp_path, monkeypatch)
    settings = services.state.settings
    settings["default_files"]["instructors"] = str(select(services, tmp_path, HEADER + PROFILE))
    settings["last_selected_files"]["instructors"] = ""
    assert generate(client).status_code == 400


def test_class_supplement_is_not_slot_availability(tmp_path, monkeypatch):
    services, client, files = ready_run(tmp_path, monkeypatch)
    files[STAFF_FILE] = _csv_text(STAFF_FILE, [["00302", "Fresh Coach", "Active", "Instructor", "1"]])
    assert _post_bundle(client, make_bundle(files=files)).status_code == 200
    assert generate(client, "keep").status_code == 400
    assert [m["instructor_id"] for m in generate(client).json()["matches"]] == ["00302"]
    assert services.repository.get_instructor("00301")["needs_update"] is False


def test_identity_refresh_preserves_edits_across_restart(tmp_path, monkeypatch):
    services, client, _ = ready_run(tmp_path, monkeypatch)
    services.repository.update_instructor("00301", {"primary_color_id": 4, "can_teach_adapted": 1})
    preview = client.post("/api/instructors/import/preview", json={"csv": STAFF}).json()
    applied = client.post("/api/instructors/import/apply", json={"csv": preview["csv"], "accepted_ids": ["00301"]})
    assert applied.status_code == 200
    saved = _test_services(tmp_path).repository.get_instructor("00301")
    assert saved["primary_color_id"] == "4"
    assert saved["can_teach_adapted"] == 1


def test_identity_and_traits_require_explicit_qualifications(tmp_path, monkeypatch):
    services, client, _ = ready_run(tmp_path, monkeypatch)
    preview = client.post("/api/instructors/import/preview", json={"csv": STAFF.replace("00301", "009")}).json()
    client.post("/api/instructors/import/apply", json={"csv": preview["csv"], "accepted_ids": ["009"]})
    saved = services.repository.get_instructor("009")
    assert saved["needs_update"] is True
    assert saved["can_teach_adapted"] is None
    traits = dict(primary_color_id=1, secondary_color_id=2, primary_style_id=3, secondary_style_id=4)
    assert services.repository.update_instructor("009", traits)["needs_update"] is True
    explicit = dict(can_teach_babies=0, can_teach_adults=0, can_teach_adapted=0)
    assert services.repository.update_instructor("009", explicit)["needs_update"] is False


def test_blank_capability_stays_incomplete_after_name_edit(tmp_path):
    repo = _test_services(tmp_path).repository
    repo.apply_instructors_import(HEADER + PROFILE.replace(",1,1,1,", ",1,,1,"), ["00301"])
    assert repo.update_instructor("00301", {"first_name": "Edited"})["needs_update"] is True


def test_path_import_preserves_curated_profile(tmp_path, monkeypatch):
    services, client, _ = ready_run(tmp_path, monkeypatch)
    source = select(services, tmp_path, "instructor_id,first_name,last_name\n00301,Fresh,Identity\n")
    services.repository.import_instructors_csv(source)
    assert services.repository.get_instructor("00301")["primary_color_id"] == "1"


def test_explicit_csv_mode_rejects_defaults_but_allows_complete_rows(tmp_path, monkeypatch):
    services, client, _ = ready_run(tmp_path, monkeypatch)
    select(services, tmp_path, HEADER + PROFILE, database=False)
    assert generate(client, "keep").status_code == 200
    select(services, tmp_path, HEADER + PROFILE.replace(",0,0\n", ",1,0\n"), database=False)
    assert generate(client, "keep").status_code == 400
    assert generate(client).json()["matches"] == []
    select(services, tmp_path, STAFF, database=False)
    assert generate(client).json()["matches"] == []


def test_csv_editor_completes_only_confirmed_instructors(tmp_path, monkeypatch):
    services, client, _ = ready_run(tmp_path, monkeypatch)
    blank = PROFILE.replace(",1,1,1,", ",,,,")
    source = select(services, tmp_path, HEADER + blank + blank.replace("00301", "00302"), database=False)
    assert source.read_text().count(",,,,") == 2
    assert generate(client).json()["matches"] == []

    editor = "/api/instructor_style_color_editor"
    loaded = client.post(f"{editor}/load", json={}).json()

    def save(version, row, **fields):
        response = client.post(f"{editor}/save", json={
            "source_version": version, "updates": [{"source_row_number": row, **fields}],
        })
        assert response.status_code == 200
        return response.json()["source_version"]

    version = save(loaded["source_version"], 2, primary_color_id=1, can_teach_babies=True)
    assert generate(client).json()["matches"] == []
    save(version, 2, can_teach_adults=True, can_teach_adapted=True)
    result = generate(client).json()
    assert [m["instructor_id"] for m in result["matches"]] == ["00301"]
    assert [e["instructor_id"] for e in result["incomplete_instructors"]] == ["00302"]


@pytest.mark.parametrize("database", [True, False])
def test_unknown_trait_removes_the_score_and_never_the_instructor(tmp_path, monkeypatch, database):
    services, client, _ = ready_run(tmp_path, monkeypatch)
    if database:
        services.repository.update_instructor("00301", {"primary_color_id": 999})
    else:
        profiles = PROFILE.replace(",3,4,", ",999,4,") + PROFILE.replace("00301", "00302")
        select(services, tmp_path, HEADER + profiles, database=False)
    report = client.get("/api/settings").json()["source_readiness"]
    assert report["status"] == "partial"
    assert report["pool"]["usable"] == 2 and report["pool"]["incomplete"] == 1
    result = generate(client, "keep")
    match, = result.json()["matches"]
    assert match["instructor_id"] == "00301" and match["traits_missing"]
    assert match["compatibility_score"] is None and match["assessed_count"] == 0
    assert [m["score"] for m in match["member_review"]] == [None, None]
    incomplete, = result.json()["incomplete_instructors"]
    assert incomplete["instructor_id"] == "00301" and "primary_color_id" in incomplete["missing_fields"]


@pytest.mark.parametrize(("kind", "key"), [("color", "personality_colors"), ("style", "instructor_styles")])
def test_retired_picks_are_grandfathered_only_in_the_same_field(tmp_path, monkeypatch, kind, key):
    services, client, _ = ready_run(tmp_path, monkeypatch)
    lookup = tmp_path / f"{kind}.csv"
    lookup.write_text(f"{kind}_id,{kind}_name,retired\n1,Old,1\n001,New,\n2,Other,\n", encoding="utf-8")
    services.state.settings["last_selected_files"][key] = str(lookup)
    primary, secondary = f"primary_{kind}_id", f"secondary_{kind}_id"
    url = "/api/instructors/00301"
    assert client.patch(url, json={primary: "1", "first_name": "Synthetic"}).status_code == 200
    exported = client.get("/api/instructors/export?q=Synthetic")
    assert "Old (retired)" in exported.text
    preview = client.post("/api/instructors/import/preview", json={"csv": exported.text})
    assert preview.json()["unchanged"] == 1
    assert client.patch(url, json={secondary: "1"}).status_code == 400
    assert client.patch(url, json={primary: "001"}).json()["instructor"][primary] == "001"
    assert client.patch(url, json={primary: 1}).status_code == 400

    csv_text = f"instructor_id,{primary}\n00401,001\n00402,1\n"
    rejected = client.post("/api/instructors/import/apply", json={
        "csv": csv_text, "accepted_ids": ["00401", "00402"],
    })
    assert rejected.status_code == 400 and "retired" in rejected.text.lower()
    assert services.repository.get_instructor("00401") is None
    assert services.repository.get_instructor("00402") is None

    profile = "00301,Example,Coach,1,2,1,2,1,1,1,0,0\n"
    pool = select(services, tmp_path, HEADER + profile, database=False)
    editor = "/api/instructor_style_color_editor/"
    loaded = client.post(editor + "load", json={}).json()
    assert loaded[kind + "s"][0] == {"id": "1", "name": "Old", "retired": True}
    saved = client.post(editor + "save", json={
        "source_version": loaded["source_version"],
        "updates": [{"source_row_number": 2, primary: "1", "can_teach_adapted": False}],
    })
    assert saved.status_code == 200
    before = pool.read_bytes()
    rejected = client.post(editor + "save", json={
        "source_version": saved.json()["source_version"],
        "updates": [{"source_row_number": 2, secondary: "1"}],
    })
    assert rejected.status_code == 400 and "retired" in rejected.text.lower()
    assert pool.read_bytes() == before
