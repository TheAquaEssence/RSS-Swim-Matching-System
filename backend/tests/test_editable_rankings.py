"""Exercise editable reference rankings through the source app and isolated worker."""

import csv
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import db, server
from backend.tests.roster_support import _test_services

LOAD = "/api/rankings_editor/load"
SAVE = "/api/rankings_editor/save"


def _write(path, columns, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(columns)
        writer.writerows(rows)


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "_db_path", None)
    monkeypatch.setenv("AQUA_LOG_DIR", str(tmp_path / "logs"))
    services = _test_services(tmp_path / "app")
    files = services.state.settings["last_selected_files"]
    bundles = tmp_path / "references"
    bundles.mkdir()
    for kind, lookup, metadata in (
        ("color", "personality_colors", {"traits": "Synthetic traits"}),
        ("style", "instructor_styles", {"style_code": "TEST", "traits": "Synthetic traits", "expertise_area": ""}),
    ):
        item_column = f"{kind}_id"
        lookup_path = bundles / f"{lookup}.csv"
        files[lookup] = str(lookup_path)
        _write(
            lookup_path, [item_column, f"{kind}_name", *metadata],
            [(item_id, name, *metadata.values()) for item_id, name in (("001", "Padded"), ("1", "Plain"), ("spare", "Spare"))],
        )
        purpose = f"swimmer_type_{kind}_rankings"
        rankings_path = bundles / f"{purpose}.csv"
        files[purpose] = str(rankings_path)
        _write(rankings_path, ["swimmer_type_id", item_column, "rank"], [
            (type_id, item, rank)
            for type_id, order in (("001", ("001", "1", "spare")), ("1", ("1", "001", "spare")))
            for rank, item in enumerate(order, 1)
        ])

    types = bundles / "swimmer_types.csv"
    _write(types, ["swimmer_type_id", "swimmer_type_name"], [("001", "Padded type"), ("1", "Plain type")])
    files["swimmer_types"] = str(types)

    for purpose, columns, rows in (
        ("classes", ["class_id", "day_of_week", "start_time", "end_time", "swimmer_1_id"],
         [("01", "Monday", "09:00", "09:30", "01")]),
        ("swimmers", ["swimmer_id", "first_name", "last_name", "swimmer_type_id", "age", "skill_level", "has_special_needs"],
         [("01", "First", "Swimmer", "001", "7", "3", "0")]),
        ("instructors", [
            "instructor_id", "first_name", "last_name", "primary_color_id", "secondary_color_id",
            "primary_style_id", "secondary_style_id", "is_team_captain", "can_teach_NL",
            "can_teach_babies", "can_teach_adults", "can_teach_adapted",
        ], [("01", "First", "Coach", "001", "1", "001", "1", "0", "0", "0", "0", "0")]),
    ):
        path = tmp_path / f"{purpose}.csv"
        _write(path, columns, rows)
        files[purpose] = str(path)
    services.state.settings["use_db_instructors"] = False
    return TestClient(server.create_app(services)), services


def _editor_payload(client, kind):
    purpose = f"swimmer_type_{kind}_rankings"
    response = client.post(LOAD, json={"purpose": purpose})
    assert response.is_success, response.text
    loaded = response.json()["swimmer_types"]
    return {
        "purpose": purpose,
        "items": loaded[0]["items"],
        "swimmer_types": [
            {"id": typ["id"], "item_keys": [item["client_key"] for item in typ["items"]]} for typ in loaded
        ],
    }


def _generate(client):
    return client.post("/api/generate", json={"history_source": "none"})


def _edit_csv(path, operation):
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
        headers = reader.fieldnames
    operation(rows)
    _write(path, headers, ([row[field] for field in headers] for row in rows))


@pytest.mark.parametrize(("primary", "secondary", "score"), [
    ("001", "1", 100),
    ("1", "001", 75),
    ("spare", "001", 25),
])
def test_selected_partner_staff_editor_preserves_trait_ids(app, tmp_path, primary, secondary, score):
    client, _ = app
    source = tmp_path / "ActiveStaff.csv"
    _write(source, ["Staff ID", "Name", "Status", "Position", "Instructor"], [
        ("01", "First Coach", "Active", "Instructor", "1"),
    ])
    selected = client.post("/api/pick_file", json={"purpose": "instructors", "selected_path": str(source)})
    assert selected.is_success, selected.text

    traits = {
        "primary_color_id": primary, "secondary_color_id": secondary,
        "primary_style_id": primary, "secondary_style_id": secondary,
    }
    editor = "/api/instructor_style_color_editor"
    loaded = client.post(f"{editor}/load", json={})
    assert loaded.is_success, loaded.text
    saved = client.post(f"{editor}/save", json={
        "source_version": loaded.json()["source_version"],
        "updates": [{
            "source_row_number": 2, **traits,
            "can_teach_babies": False, "can_teach_adults": False, "can_teach_adapted": False,
        }],
    })
    assert saved.is_success, saved.text

    preview = client.post("/api/instructors/import/preview", json={"csv": source.read_text(encoding="utf-8-sig")})
    assert preview.is_success, preview.text
    row, = preview.json()["new"]
    assert row["instructor_id"] == "01"
    assert {field: row[field] for field in traits} == traits

    generated = _generate(client)
    assert generated.is_success, generated.text
    assert generated.json()["unassigned"] == []
    match, = generated.json()["matches"]
    assert (match["instructor_id"], match["compatibility_score"]) == ("01", score)

    explained = client.get("/xai/api/match/0")
    assert explained.is_success, explained.text
    breakdown = explained.json()["breakdown"]
    assert breakdown["score"] == breakdown["color_score"] == breakdown["style_score"] == score
    labels = {"001": "Padded", "1": "Plain", "spare": "Spare"}
    for field, trait_id in traits.items():
        assert breakdown["detail"][field.removesuffix("_id")]["label"] == labels[trait_id]


@pytest.mark.parametrize(("choice", "expected"), [("1", 0), ("001", 100)])
def test_repeated_extreme_traits_still_assign_the_only_instructor(app, choice, expected):
    client, services = app
    files = services.state.settings["last_selected_files"]
    for kind, lookup in (("color", "personality_colors"), ("style", "instructor_styles")):
        for key in (lookup, f"swimmer_type_{kind}_rankings"):
            path = Path(files[key])
            with path.open(encoding="utf-8", newline="") as source:
                header, *rows = csv.reader(source)
            column = header.index(f"{kind}_id")
            _write(path, header, [row for row in rows if row[column] != "spare"])
    _edit_csv(Path(files["instructors"]), lambda rows: rows[0].update(
        primary_color_id=choice, secondary_color_id=choice,
        primary_style_id=choice, secondary_style_id=choice,
    ))
    generated = _generate(client)
    assert generated.is_success, generated.text
    match, = generated.json()["matches"]
    assert (match["instructor_id"], match["compatibility_score"]) == ("01", expected)
    explained = client.get("/xai/api/match/0")
    assert explained.is_success, explained.text
    breakdown = explained.json()["breakdown"]
    assert breakdown["color_score"] == breakdown["style_score"] == breakdown["score"] == expected


def _select_demo_traits(services, *, colors, styles):
    files = services.state.settings["last_selected_files"]
    source = services.paths.app_root / "data" / "source"
    for purpose in ("personality_colors", "instructor_styles", "swimmer_types",
                    "swimmer_type_color_rankings", "swimmer_type_style_rankings"):
        Path(files[purpose]).write_bytes((source / f"{purpose}.csv").read_bytes())
    _edit_csv(Path(files["swimmers"]), lambda rows: rows[0].update(swimmer_type_id="1"))
    _edit_csv(Path(files["instructors"]), lambda rows: rows[0].update(
        primary_color_id=colors[0], secondary_color_id=colors[1],
        primary_style_id=styles[0], secondary_style_id=styles[1],
    ))


def test_repeated_colour_correction_staffs_previously_unassigned_booking(app):
    client, services = app
    _select_demo_traits(services, colors=("4", "4"), styles=("3", "6"))

    # The old colour component was -14.29 and the style component was 7.69.
    # Their mean (-3.30) fell below the zero assignment floor.
    generated = _generate(client)
    assert generated.is_success, generated.text
    assert generated.json()["unassigned"] == []
    match, = generated.json()["matches"]
    assert (match["instructor_id"], match["compatibility_score"]) == ("01", 3.85)


def test_reopened_result_keeps_recorded_score_when_current_rules_differ(app):
    client, services = app
    _select_demo_traits(services, colors=("4", "3"), styles=("1", "2"))
    payload = _editor_payload(client, "color")
    payload["items"].append({"client_key": "new-colour", "name": "Fifth colour"})
    for swimmer_type in payload["swimmer_types"]:
        swimmer_type["item_keys"].append("new-colour")
    saved = client.post(SAVE, json=payload)
    assert saved.is_success, saved.text

    generated = _generate(client)
    assert generated.is_success, generated.text
    fresh_detail = client.get("/xai/api/match/0").json()
    assert fresh_detail["match"]["compatibility_score"] == fresh_detail["breakdown"]["score"] == 65
    assert "legacy_scoring" not in fresh_detail

    job = Path(services.state.last_job_dir)
    result_path = job / "result.json"
    stored_result = json.loads(result_path.read_text(encoding="utf-8"))
    # The older rules used the four-colour scale even with a fifth reference.
    del stored_result["scoring_rules_version"]
    stored_result["matches"][0]["compatibility_score"] = 50.0
    result_path.write_text(json.dumps(stored_result), encoding="utf-8")
    profile_path = job / "profiles.json"
    stored_profiles = json.loads(profile_path.read_text(encoding="utf-8"))
    stored_profiles["swimmers"]["01"]["swimmer_type_id"] = 1
    stored_profiles["instructors"]["01"].update(
        primary_color_id=4, secondary_color_id=3, primary_style_id=1, secondary_style_id=2,
    )
    profile_path.write_text(json.dumps(stored_profiles), encoding="utf-8")

    restarted = _test_services(services.paths.app_data_root)
    assert Path(restarted.state.last_job_dir) == job
    with TestClient(server.create_app(restarted)) as reopened:
        detail = reopened.get("/xai/api/match/0").json()
        assert detail["legacy_scoring"] is True
        assert detail["match"]["compatibility_score"] == 50
        assert detail["breakdown"]["score"] == 65


def test_pair_with_repeated_worst_color_has_finite_compatibility(app):
    client, services = app
    payload = _editor_payload(client, "style")
    payload["items"].extend([
        {"client_key": "new-first", "name": "First added"},
        {"client_key": "new-second", "name": "Second added"},
    ])
    payload["swimmer_types"][0]["item_keys"] = [
        "new-first", "new-second", "existing-1", "existing-spare", "existing-001",
    ]
    payload["swimmer_types"][1]["item_keys"] = [
        "new-first", "existing-1", "new-second", "existing-001", "existing-spare",
    ]
    saved = client.post(SAVE, json=payload)
    assert saved.is_success, saved.text

    files = services.state.settings["last_selected_files"]
    _edit_csv(Path(files["instructors"]), lambda rows: rows[0].update(
        primary_color_id="spare", secondary_color_id="spare",
    ))
    _edit_csv(Path(files["swimmers"]), lambda rows: rows.append(
        dict(rows[0], swimmer_id="02", swimmer_type_id="1"),
    ))
    _write(Path(files["classes"]), [
        "class_id", "day_of_week", "start_time", "end_time", "swimmer_1_id", "swimmer_2_id",
    ], [("01", "Monday", "09:00", "09:30", "01", "02")])

    # The unbounded color score (-25) previously made the two member scores
    # -7.5 and 7.5, so the harmonic mean divided by zero.
    generated = _generate(client)
    assert generated.is_success, generated.text
    match, = generated.json()["matches"]
    assert (match["type"], match["instructor_id"], match["compatibility_score"]) == ("pair", "01", 8)
    explained = client.get("/xai/api/match/0")
    assert explained.is_success, explained.text
    breakdown = explained.json()["breakdown"]
    assert breakdown["score"] == 8
    assert [(member["color_score"], member["score"]) for member in breakdown["member_scores"]] == [(0, 5), (0, 20)]


def test_instructor_csv_columns_disambiguate_ids_from_names(app):
    client, services = app
    files = services.state.settings["last_selected_files"]
    _write(Path(files["personality_colors"]), ["color_id", "color_name"], [
        ("blue", "Ocean"), ("yellow", "blue"),
    ])
    _write(Path(files["instructor_styles"]), ["style_id", "style_name"], [
        ("001", "Steady"), ("other", "001"),
    ])
    machine_csv = (
        "instructor_id,first_name,last_name,primary_color_id,secondary_color_id,"
        "primary_style_id,secondary_style_id,can_teach_babies,can_teach_adults,can_teach_adapted\n"
        "01,First,Coach,blue,yellow,001,other,1,0,0\n"
    )
    url = "/api/instructors/import/"
    preview = client.post(url + "preview", json={"csv": machine_csv})
    assert preview.is_success, preview.text
    instructor, = preview.json()["new"]
    assert (instructor["primary_color_id"], instructor["secondary_color_id"]) == ("blue", "yellow")
    assert (instructor["primary_style_id"], instructor["secondary_style_id"]) == ("001", "other")

    applied = client.post(url + "apply", json={"csv": machine_csv, "accepted_ids": ["01"]})
    assert applied.is_success, applied.text
    exported = client.get("/api/instructors/export")
    assert exported.is_success, exported.text
    exported_row, = list(csv.DictReader(exported.text.lstrip("\ufeff").splitlines()))
    assert (exported_row["primary_color"], exported_row["secondary_color"]) == ("Ocean", "blue")
    assert (exported_row["primary_style"], exported_row["secondary_style"]) == ("Steady", "001")
    preview = client.post(url + "preview", json={"csv": exported.text})
    assert preview.is_success, preview.text
    assert preview.json()["changed"] == preview.json()["new"] == preview.json()["warnings"] == []
    assert preview.json()["unchanged"] == 1


def test_duplicate_submitted_names_are_rejected_before_provisioning(app, monkeypatch):
    client, services = app
    payload = _editor_payload(client, "color")
    payload["items"][0]["name"] = " Renamed "
    payload["items"][1]["name"] = "rENAMED"
    files = services.state.settings["last_selected_files"]
    selections = dict(files)
    paths = [Path(files[key]) for key in ("personality_colors", payload["purpose"])]
    before = [path.read_bytes() for path in paths]

    def unexpected_provisioning(*args, **kwargs):
        pytest.fail("Duplicate names reached writable resource provisioning")

    monkeypatch.setattr(server, "get_writable_setting_path", unexpected_provisioning)
    response = client.post(SAVE, json=payload)
    assert response.status_code == 400
    assert "name already exists" in response.json()["error"]
    assert files == selections
    assert [path.read_bytes() for path in paths] == before


def test_rename_frees_the_old_name_for_addition_in_the_same_save(app):
    client, _ = app
    payload = _editor_payload(client, "color")
    payload["items"][0]["name"] = "Renamed"
    payload["items"].insert(0, {"client_key": "new", "name": " Padded "})
    for typ in payload["swimmer_types"]:
        typ["item_keys"].append("new")

    response = client.post(SAVE, json=payload)
    assert response.is_success, response.text
    saved = _editor_payload(client, "color")
    assert {item["id"]: item["name"] for item in saved["items"]} == {
        "001": "Renamed", "1": "Plain", "spare": "Spare", "2": "Padded",
    }


@pytest.mark.parametrize("kind", ["color", "style"])
@pytest.mark.parametrize("change", ["start", "middle", "end", "rename", "reorder", "retire"])
def test_reference_edits_round_trip_to_score_and_explanation(app, kind, change):
    client, services = app
    payload = _editor_payload(client, kind)
    items = payload["items"]
    type_orders = [typ["item_keys"] for typ in payload["swimmer_types"]]
    files = services.state.settings["last_selected_files"]
    selected_id = "001"
    expected_name = "Padded"
    expected_count = 3

    if change in {"start", "middle", "end"}:
        pos = {"start": 0, "middle": 1, "end": 3}[change]
        selected_id, expected_name, expected_count = "2", "Added", 4
        items.append({"client_key": "new", "name": expected_name})
        for order in type_orders:
            order.insert(pos, "new")
        _edit_csv(Path(files["instructors"]), lambda rows: rows[0].update({f"primary_{kind}_id": selected_id}))
    elif change == "rename":
        expected_name = "Renamed"
        items[0]["name"] = expected_name
    elif change == "reorder":
        type_orders[0].reverse()
    else:
        lookup = "personality_colors" if kind == "color" else "instructor_styles"
        references = client.post("/api/reference_table/load", json={"purpose": lookup}).json()["items"]
        references[0]["retired"] = True
        saved = client.post("/api/reference_table/save", json={"purpose": lookup, "items": references})
        assert saved.is_success, saved.text
        payload = _editor_payload(client, kind)
        assert payload["items"][0]["retired"]
        expected_name = "Padded (retired)"

    selected_key = "new" if selected_id == "2" else f"existing-{selected_id}"
    expected_rank = type_orders[0].index(selected_key) + 1
    lookup_key = "personality_colors" if kind == "color" else "instructor_styles"
    original_profiles = Path(files["instructors"]).read_bytes()
    saved = client.post(SAVE, json=payload)
    assert saved.is_success, saved.text
    assert saved.json()["lookup_updated"] is (change not in {"reorder", "retire"})
    assert Path(files["instructors"]).read_bytes() == original_profiles
    reloaded = _editor_payload(client, kind)
    assert len(reloaded["items"]) == expected_count
    assert reloaded["items"][expected_rank - 1]["id"] == selected_id

    generated = _generate(client)
    assert generated.is_success, generated.text
    match, = generated.json()["matches"]
    assert (match["instructor_id"], match["match_type"]) == ("01", "compatibility")
    frozen = Path(services.state.last_job_dir) / "reference_inputs"
    for key in (lookup_key, payload["purpose"], "swimmer_types"):
        assert (frozen / f"{key}.csv").read_bytes() == Path(files[key]).read_bytes()

    # The dashboard uses job references even after the selected ranking file changes.
    Path(files[payload["purpose"]]).write_text("changed after solve", encoding="utf-8")
    explained = client.get("/xai/api/match/0")
    assert explained.is_success, explained.text
    breakdown = explained.json()["breakdown"]
    assert breakdown["score"] == match["compatibility_score"]
    detail = breakdown["detail"]
    trait = detail[f"primary_{kind}"]
    assert (trait["rank"], trait["of"], trait["label"]) == (expected_rank, expected_count, expected_name)
    assert trait["points"] == expected_count - expected_rank + 1
    assert detail[f"{kind}_max"] == 3 * expected_count - 1
    assert detail[f"{kind}_min"] == 4


@pytest.mark.parametrize(("color_count", "style_count", "color_rank", "style_rank", "considerations"), [
    (1, 1, 1, 1, []),
    (2, 2, 1, 1, []),
    (2, 2, 2, 2, []),
    (3, 3, 2, 2, []),
    (3, 3, 3, 3, ["Primary color (Color 3) is #3/3", "Teaching style (Style 3) is #3/3"]),
    (5, 7, 5, 7, ["Primary color (Color 5) is #5/5", "Teaching style (Style 7) is #7/7"]),
    (5, 7, 4, 5, []),
    (3, 4, 3, 3, ["Primary color (Color 3) is #3/3", "Teaching style (Style 3) is #3/4"]),
])
def test_written_explanation_uses_each_ranking_length(
    app, color_count, style_count, color_rank, style_rank, considerations,
):
    client, services = app
    files = services.state.settings["last_selected_files"]
    _write(Path(files["personality_colors"]), ["color_id", "color_name", "traits"], [
        (rank, f"Color {rank}", "Synthetic traits") for rank in range(1, color_count + 1)
    ])
    _write(Path(files["instructor_styles"]), ["style_id", "style_name", "style_code", "traits", "expertise_area"], [
        (rank, f"Style {rank}", "TEST", "Synthetic traits", "") for rank in range(1, style_count + 1)
    ])
    for kind, count in (("color", color_count), ("style", style_count)):
        _write(Path(files[f"swimmer_type_{kind}_rankings"]), ["swimmer_type_id", f"{kind}_id", "rank"], [
            (type_id, rank, rank) for type_id in ("001", "1") for rank in range(1, count + 1)
        ])
    _edit_csv(Path(files["instructors"]), lambda rows: rows[0].update(
        primary_color_id=color_rank, secondary_color_id="1", primary_style_id=style_rank, secondary_style_id="1",
    ))

    generated = _generate(client)
    assert generated.is_success, generated.text
    match, = generated.json()["matches"]
    explanation = match["explanation"]
    if color_rank == style_rank == 1:
        assert match["compatibility_score"] == 100
    assert (f"  + Primary color (Color {color_rank}) is #{color_rank} choice" in explanation) == (color_rank <= 2)
    assert (f"  + Teaching style (Style {style_rank}) is #{style_rank} choice" in explanation) == (style_rank <= 2)
    assert ("Considerations:" in explanation) == bool(considerations)
    assert [line for line in explanation.splitlines() if line.startswith("  - ")] == [
        f"  - {signal} for Padded type" for signal in considerations
    ]


@pytest.mark.parametrize("kind", ["color", "style"])
@pytest.mark.parametrize("fault", ["duplicate ranking", "incomplete rankings", "unknown lookup ID", "unknown swimmer type ID"])
def test_invalid_rankings_are_rejected_at_each_boundary(app, kind, fault, monkeypatch):
    client, services = app
    payload = _editor_payload(client, kind)
    generated = _generate(client)
    assert generated.is_success, generated.text
    frozen = Path(services.state.last_job_dir) / "reference_inputs"
    files = services.state.settings["last_selected_files"]
    rankings = Path(files[payload["purpose"]])
    lookup = Path(files["personality_colors" if kind == "color" else "instructor_styles"])
    settings = services.paths.settings_path
    before = {path: path.read_bytes() if path.exists() else None for path in (lookup, rankings, settings)}
    before_selections = dict(files)

    order = payload["swimmer_types"][0]["item_keys"]
    if fault == "duplicate ranking":
        order[1] = order[0]
    elif fault == "incomplete rankings":
        order.pop()
    elif fault == "unknown lookup ID":
        payload["items"][0]["id"] = "missing"
    else:
        payload["swimmer_types"][0]["id"] = "missing"

    def corrupt_rows(rows):
        if fault == "duplicate ranking":
            rows.insert(1, dict(rows[0]))
        elif fault == "incomplete rankings":
            rows.pop(2)
        elif fault == "unknown lookup ID":
            rows[0][f"{kind}_id"] = "missing"
        else:
            rows[0]["swimmer_type_id"] = "missing"

    def unexpected_provisioning(*args, **kwargs):
        pytest.fail("Invalid rankings reached writable resource provisioning")

    monkeypatch.setattr(server, "get_writable_setting_path", unexpected_provisioning)
    save_error = client.post(SAVE, json=payload)
    assert save_error.status_code == 400
    assert fault in save_error.json()["error"]
    assert before_selections == files
    assert {path: path.read_bytes() if path.exists() else None for path in before} == before

    _edit_csv(rankings, corrupt_rows)
    services.state.last_generate_started_at = 0
    worker_error = _generate(client)
    assert worker_error.status_code == 400, worker_error.text
    assert fault in worker_error.json()["error"]
    _edit_csv(frozen / rankings.name, corrupt_rows)
    dashboard_error = client.get("/xai/api/match/0")
    assert dashboard_error.status_code == 400, dashboard_error.text
    assert dashboard_error.json()["detail"] == worker_error.json()["error"]


@pytest.mark.parametrize("saved_profiles", [False, True])
def test_padded_ids_stay_distinct_through_save_to_explanation(app, saved_profiles):
    client, services = app
    for kind in ("color", "style"):
        payload = _editor_payload(client, kind)
        assert {item["id"] for item in payload["items"]} == {"001", "1", "spare"}
        assert [typ["id"] for typ in payload["swimmer_types"]] == ["001", "1"]
        saved = client.post(SAVE, json=payload)
        assert saved.is_success, saved.text

    files = services.state.settings["last_selected_files"]
    _edit_csv(Path(files["classes"]), lambda rows: rows.append(dict(rows[0], class_id="02", swimmer_1_id="02")))
    _edit_csv(Path(files["swimmers"]), lambda rows: rows.append(dict(rows[0], swimmer_id="02", swimmer_type_id="1")))
    _edit_csv(Path(files["instructors"]), lambda rows: rows.append(dict(
        rows[0], instructor_id="02", primary_color_id="1", secondary_color_id="001",
        primary_style_id="1", secondary_style_id="001",
    )))
    if saved_profiles:
        source = Path(files["instructors"])
        services.repository.import_instructors_csv(source)
        services.state.settings["use_db_instructors"] = True
    generated = _generate(client)
    assert generated.is_success, generated.text
    assert {m["swimmer_id"]: m["instructor_id"] for m in generated.json()["matches"]} == {"01": "01", "02": "02"}
    for index in range(2):
        explained = client.get(f"/xai/api/match/{index}").json()
        type_id = {"01": "001", "02": "1"}[explained["swimmer"]["swimmer_id"]]
        other = {"001": "1", "1": "001"}[type_id]
        assert explained["swimmer"]["swimmer_type_id"] == type_id
        assert explained["breakdown"]["score"] == 100
        for kind in ("color", "style"):
            assert explained["instructor"][f"primary_{kind}_id"] == type_id
            assert explained["instructor"][f"secondary_{kind}_id"] == other
            detail = explained["breakdown"]["detail"]
            assert detail[f"primary_{kind}"]["rank"] == 1
            assert detail[f"secondary_{kind}"]["rank"] == 2


@pytest.mark.parametrize("kind", ["color", "style"])
def test_reference_editor_rejects_deletion_without_writes(app, kind):
    client, services = app
    lookup_key = "personality_colors" if kind == "color" else "instructor_styles"
    files = services.state.settings["last_selected_files"]
    ranking_path = Path(files[f"swimmer_type_{kind}_rankings"])
    instructor_path = Path(files["instructors"])
    before = {path: path.read_bytes() for path in (ranking_path, instructor_path, Path(files[lookup_key]))}

    lookup = client.post("/api/reference_table/load", json={"purpose": lookup_key}).json()
    saved = client.post("/api/reference_table/save", json={
        "purpose": lookup_key,
        "items": [item for item in lookup["items"] if item["id"] != "spare"],
    })
    assert saved.status_code == 400
    assert "cannot be deleted" in saved.json()["error"]
    assert {path: path.read_bytes() for path in before} == before


def test_retirement_preserves_frozen_results_and_default_scores(app):
    client, services = app
    _select_demo_traits(services, colors=("4", "3"), styles=("1", "2"))
    original, = _generate(client).json()["matches"]
    job = Path(services.state.last_job_dir)
    snapshot = {path: path.read_bytes() for path in (job / "reference_inputs").glob("*.csv")}
    for purpose, selected in (("personality_colors", "4"), ("instructor_styles", "1")):
        items = client.post("/api/reference_table/load", json={"purpose": purpose}).json()["items"]
        next(item for item in items if item["id"] == selected)["retired"] = True
        saved = client.post("/api/reference_table/save", json={"purpose": purpose, "items": items})
        assert saved.is_success, saved.text

    assert {path: path.read_bytes() for path in snapshot} == snapshot
    with TestClient(server.create_app(_test_services(services.paths.app_data_root))) as reopened:
        previous = reopened.get("/xai/api/match/0").json()["breakdown"]
        assert previous["score"] == original["compatibility_score"]
        assert "(retired)" not in previous["detail"]["primary_color"]["label"]

    services.state.last_generate_started_at = 0
    current, = _generate(client).json()["matches"]
    assert current["compatibility_score"] == original["compatibility_score"]
    profile = client.get("/api/profile/instructor/01").json()["profile"]
    for kind in ("color", "style"):
        assert profile[f"primary_{kind}_name"].endswith(" (retired)")
