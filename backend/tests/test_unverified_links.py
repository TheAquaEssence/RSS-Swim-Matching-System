"""Confirmed teaching outranks unverified enrollment links, and unusable rows are named without their values."""

import itertools
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import db, server
from backend.history_reduction import UNDATED, history_records, reduce_database_history
from backend.jackrabbit_bundle import PAIRINGS_FILE
from backend.tests.roster_support import _csv_text, _post_bundle, _test_services, make_bundle, pair_files, ready_run
from backend.tests.test_booking_scope import client, edit  # noqa: F401
from backend.tests.test_history_runs import finish, only, rows_of, start
from backend.tests.test_slot_selection import roster

COUNTS = "swimmer_id,instructor_id,session,num_sessions\n"
EVENTS = "swimmer_id,instructor_id,session,num_sessions,history_version,evidence,slot_start,role,class_id\n"
RAW = "swimmer_id,class_id,instructor_id,class_name,session,status\n"
A = "01000000"


def link(iid, term, cid="0901"):
    return f"{A},{iid},{term},,1,enrollment,,,{cid}\n"


def lesson(iid, day, *, term="Fall", kind="actual", role="regular"):
    return f"{A},{iid},{term},,1,{kind},2026-09-{day:02d}T09:00,{role},\n"


def reported(iid, term, count):
    return f"{A},{iid},{term},{count},1,reported,,,\n"


def reduce(*rows):
    details: dict = {}
    text, reviews = reduce_database_history(EVENTS + "".join(rows), details=details)
    return text, details.get(A), reviews.get(A, "")


LINKS = [link("00302", "Fall"), link("00302", "Old"), link("00301", "Fall"), link("00301", "Old"), link("00303", "Later")]


@pytest.mark.parametrize("confirmed", [
    [reported("00302", "Fall", 4)],
    [lesson("00302", 7), lesson("00302", 14)],
    [lesson("00302", 7, kind="scheduled")],
    # Changes, covers and a missed term keep their own rules.
    [lesson("00301", 7), lesson("00302", 14)],
    [lesson("00302", 7), lesson("00301", 14, role="cover")],
    [lesson("00302", 7), lesson("00302", 14, term="Winter", kind="missed")],
    [lesson("00302", 7), lesson("00302", 14, term="Winter", kind="missed"),
     lesson("00302", 21, term="Spring", kind="missed")],
    # Genuine conflicts still ask for review.
    [reported("00302", "Fall", 20), reported("00301", "Old", 4)],
    [reported("00302", "Fall", 4), lesson("00302", 7, term="Winter")],
    [lesson("00302", 7), lesson("00301", 7)],
    # Other unknown evidence is not reinterpreted.
    [reported("00302", "Fall", 4), f"{A},00302,Old,,1,unsupported,,,\n"],
])
def test_links_never_change_what_confirmed_records_establish(confirmed):
    expected = reduce(*confirmed)
    for size in (1, 2, len(LINKS)):
        for links in itertools.combinations(LINKS, size):
            assert reduce(*links, *confirmed) == expected == reduce(*confirmed, *links)


def test_expected_outcomes_behind_the_invariant():
    assert reduce(*LINKS, reported("00302", "Fall", 4))[1:] == (
        {"familiar": ["00302"], "backups": {"00302": {"counts": {"reported": 4}, "last": ""}}}, UNDATED)
    assert reduce(*LINKS, lesson("00302", 7))[1:] == (
        {"familiar": ["00302"], "instructor_id": "00302", "counts": {"actual": 1}}, "")
    assert reduce(*LINKS, reported("00302", "Fall", 20), reported("00301", "Old", 4))[2].startswith("Ambiguous")
    assert reduce(*LINKS, reported("00302", "Fall", 4), lesson("00302", 7, term="Winter"))[2] == UNDATED
    assert reduce(*LINKS, reported("00302", "Fall", 4), f"{A},00302,Old,,1,unsupported,,,\n")[2] == UNDATED


@pytest.mark.parametrize("rows, flag", [
    ([LINKS[0]], "Insufficient"),
    (LINKS, "Ambiguous"),
    # A missed term is no lesson, so the link still needs review.
    ([LINKS[0], lesson("00302", 7, kind="missed")], "Insufficient"),
])
def test_links_alone_earn_nothing_and_stay_flagged(rows, flag):
    text, details, review = reduce(*rows)
    assert text == COUNTS and details == {"familiar": []} and review.startswith(flag)


def test_one_swimmers_lessons_do_not_settle_another_swimmers_links():
    rows = EVENTS + lesson("00302", 7) + link("00301", "Old").replace(A, "01001000")
    _, reviews = reduce_database_history(rows)
    assert list(reviews) == ["01001000"]


def test_saved_csv_and_optional_save_keep_priority_and_links(tmp_path, monkeypatch):
    services, api, _ = ready_run(tmp_path, monkeypatch)
    text = EVENTS + "".join(row.replace(A, "00101") for row in (link("00301", "Old"), reported("00302", "Fall", 4)))
    path = tmp_path / "one_run.csv"
    path.write_text(text)
    before = db.load_historical_pairings_csv()

    def run(source):
        result = api.post("/api/generate", json=dict(assignment_choice="reassign"))
        assert result.status_code == 200, result.text
        match, = result.json()["matches"]
        assert result.json()["history"]["source"] == source
        details = json.loads((Path(services.state.last_job_dir) / "history_evidence.json").read_text())
        return match, details.get("00101", {})

    # Nothing is saved yet, so the default run has no lessons to use.
    assert run("database")[0]["match_type"] != "continuity"
    services.state.settings["last_selected_files"]["historical_pairings"] = str(path)
    match, details = run("csv")
    assert (match["match_type"], str(match["instructor_id"])) == ("continuity", "00302")
    counted = {"00302": {"counts": {"reported": 4}, "last": ""}}
    assert details["backups"] == counted and details["familiar"] == ["00302"]
    assert db.load_historical_pairings_csv() == before
    # The next run returns to saved history until staff save the file separately.
    assert run("database")[0]["match_type"] != "continuity"
    upload = {"file": ("history.csv", text)}
    assert api.post("/api/history/preview", files=upload).status_code == 200
    assert db.load_historical_pairings_csv() == before
    assert api.post("/api/history/import", files=upload).json()["ok"]
    match, details = run("database")
    assert (match["match_type"], str(match["instructor_id"])) == ("continuity", "00302")
    assert details["backups"] == counted
    listed = api.post("/api/history/relationships", json=dict(history_source="database")).json()["rows"]
    states = {(r["instructor_id"], r["session"]): (r["state"], r["evidence"]) for r in listed if r["swimmer_id"] == "00101"}
    assert states["00301", "Old"] == ("link", "archive link only")
    assert states["00302", "Fall"][0] == "counted"


def test_single_slot_bundle_links_do_not_cancel_saved_lessons(tmp_path, monkeypatch):
    services, api, files = ready_run(tmp_path, monkeypatch)
    db.import_history_csv(COUNTS + "00101,00302,Fall,4\n", origin="staff")

    def run():
        result = api.post("/api/generate", json=dict(assignment_choice="reassign")).json()
        return result["matches"][0]["match_type"], result["matches"][0]["instructor_id"]

    before = run()
    assert before[0] == "continuity"
    files[PAIRINGS_FILE] += "00101,00190,00301,Past group,Spring 2025,archived\r\n00101,00191,00302,Past group,Fall,archived\r\n"
    for imported in (2, 0):
        result = _post_bundle(api, make_bundle(files=files)).json()
        assert result["ok"] and result["pairings_imported"] == imported
        assert run() == before
    stored = db.load_historical_pairings_csv()
    assert stored.count("enrollment") == 2 and "00101,00302,Fall,4,1,reported" in stored


def test_shared_slots_keep_lessons_beside_saved_and_bundled_links(client):  # noqa: F811
    db.import_history_csv(EVENTS + reported("00302", "Winter", 3) + link("00301", "Old"))
    bundle = edit(roster([1]), PAIRINGS_FILE, lambda rows: rows.extend([
        [A, "09997", "00301", "", "Autumn", "archived"], [A, "09998", "00301", "", "", "archived"]]))
    current = start(client, bundle)
    warning, = [w for w in current["warnings"] if w.startswith("Archived links skipped")]
    assert "session (term) missing: 1" in warning and A not in warning
    listed = rows_of(client)
    assert listed[A, "00301", "Old"]["state"] == listed[A, "00301", "Autumn"]["state"] == "link"
    slot, = finish(client, current, [0])
    assert (only(slot)["origin"], only(slot)["instructor"]) == ("continuity", "00302")


def raw_pairings():
    """Rows 3 and 6 have no term, row 4 is blank and row 7 has two bad IDs and no term."""
    return RAW + (
        "00101,00190,00301,One,Spring,archived\n"
        "00101,00191,00301,Two,,archived\n"
        "\n"
        "00102,00192,00301,\"Two\nlines\",Spring,archived\n"
        "00102,00193,00301,Four, ,archived\n"
        "secret-name,00194,,Five,,archived\n"
        "00103,00195,,Six,,active\n")


def test_raw_pairings_rejection_names_every_row_and_no_value(tmp_path):
    api = TestClient(server.create_app(_test_services(tmp_path)))
    for route in ("preview", "import"):
        result = api.post(f"/api/history/{route}", files={"file": ("pairings.csv", raw_pairings())})
        assert result.status_code == 400
        message = result.json()["error"]
        assert "3 invalid rows. Nothing was used or saved." in message
        assert "session (term) missing: 3 (rows 3, 6, 7)" in message
        assert "swimmer_id missing or not numeric: 1 (row 7)" in message
        assert "instructor_id missing or not numeric: 1 (row 7)" in message
        for value in ("secret", "00101", "00301", "Spring", "Four"):
            assert value not in message
    assert not db.list_sessions()


def test_raw_pairings_chosen_for_one_run_explain_the_rows(tmp_path, monkeypatch):
    services, api, _ = ready_run(tmp_path, monkeypatch)
    path = tmp_path / "pairings.csv"
    path.write_text(raw_pairings())
    services.state.settings["last_selected_files"]["historical_pairings"] = str(path)
    result = api.post("/api/generate", json={"assignment_choice": "reassign"})
    assert result.status_code == 400 and "rows 3, 6, 7" in result.text and "secret" not in result.text


def test_long_row_lists_are_capped_with_a_full_count():
    text = RAW + "00101,00190,00301,One,,archived\n" * 26
    with pytest.raises(ValueError) as error:
        history_records(text)
    assert "missing: 26 (rows 2, 3" in str(error.value) and "21 and 6 more)" in str(error.value)


def test_count_faults_name_their_rows():
    with pytest.raises(ValueError) as error:
        history_records(COUNTS + "1,2,X,3\n1,2,X,4\n1,2,Y,0\n1,2,Z,some\n")
    message = str(error.value)
    assert "4 invalid rows" in message and "num_sessions not a positive whole number: 2 (rows 4, 5)" in message
    assert "conflicting counts for the same relationship and session: 2 (rows 2, 3)" in message


def test_active_rows_are_reported_when_previewing_usable_pairings(tmp_path):
    api = TestClient(server.create_app(_test_services(tmp_path)))
    text = RAW + "00101,00190,00301,One,Spring,archived\n00103,00195,,Six,,active\n"
    data = api.post("/api/history/preview", files={"file": ("pairings.csv", text)}).json()
    assert data["notices"] == ["Active enrollment rows excluded from history: 1 (row 3)."]
    assert [o["incoming"] for o in data["outcomes"]] == ["archive link only"]


def test_bundle_saves_usable_links_and_names_the_rest(tmp_path):
    api = TestClient(server.create_app(_test_services(tmp_path)))
    files = pair_files()
    files[PAIRINGS_FILE] = _csv_text(PAIRINGS_FILE, [
        ["00101", "00201", "", "Group", "", "active"],
        ["00102", "00201", "", "Group", "", "active"],
        ["00101", "00190", "00301", "Past", "", "archived"],
        ["00101", "00191", "00301", "Past", "Spring", "archived"],
        ["00101", "00192", "00301", "Past", "Spring", "archived"],
        ["00102", "00193", "", "Past", "Spring", "archived"]])
    result = _post_bundle(api, make_bundle(files=files)).json()
    assert (result["pairings_imported"], result["pairings_skipped"]) == (1, 3)
    skipped = [w for w in result["warnings"] if w.startswith("Archived links skipped")]
    assert ["(row 4 " in skipped[0], "(row 7 " in skipped[1], len(skipped)] == [True, True, 2]
    assert any("already saved or listed in this file: 1." in w for w in result["warnings"])
    assert db.load_historical_pairings_csv().count("enrollment") == 2


def test_direct_pairings_import_reports_shape_and_skips(tmp_path):
    db.init_db(tmp_path / "links.db")
    with pytest.raises(ValueError, match="Pairings row 3"):
        db.import_jackrabbit_pairings_csv(RAW + "00101,00190,00301,One,Spring,archived\n00101,00191\n")
    result = db.import_jackrabbit_pairings_csv(raw_pairings())
    assert (result["imported"], result["invalid"], len(result["problems"])) == (2, 3, 4)
    assert "secret" not in json.dumps(result)
