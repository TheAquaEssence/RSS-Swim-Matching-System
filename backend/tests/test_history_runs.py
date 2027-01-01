"""Saved history by default, one-run CSV overrides and local corrections across both workflows."""

import csv
import io
import json
from pathlib import Path

from fastapi.testclient import TestClient

from backend import db, server
from backend.jackrabbit_bundle import PAIRINGS_FILE
from backend.tests.roster_support import _test_services, ready_run
from backend.tests.test_booking_scope import adjust, client, edit, report  # noqa: F401
from backend.tests.test_review_actions import apply, propose
from backend.tests.test_slot_selection import POOL, generate, preview, roster, selection

HEADER = "swimmer_id,instructor_id,session,num_sessions\n"
A, B = "01000000", "01001000"


def start(client, bundle, history=None, **fields):  # noqa: F811
    files = {"bundle": ("test.json", bundle), "profiles": ("pool.csv", POOL)}
    if history is not None:
        files["history"] = ("history.csv", history)
    result = client.post("/api/weekly/preview", data={"mode": "shared", "choice": "reassign", **fields}, files=files)
    assert result.status_code == 200, result.text
    return result.json()


def finish(client, current, indices):  # noqa: F811
    return generate(client, "/api/weekly/" + current["id"], selection(current["slots"], indices))


def only(slot):
    booking, = slot["results"].values()
    return booking


def rows_of(client):  # noqa: F811
    data = client.get(f"/api/weekly/{report(client)['id']}/history").json()
    return {(r["swimmer_id"], r["instructor_id"], r["session"]): r for r in data["rows"]}


def test_saved_history_is_the_default_for_every_slot_and_stays_frozen(client):  # noqa: F811
    db.import_history_csv(HEADER + f"{A},00302,Winter,3\n{B},00302,Winter,3\n09999,00301,Winter,4\n")
    current = start(client, roster([1, 1]))
    assert current["history_source"] == "database"
    assert current["history_summary"] == dict(source="database", terms=["Winter"], slots=2, swimmers=2, covered=2,
                                              links=0, message="")
    # Later storage changes, even while confirming something else, need a new preview.
    db.import_history_csv(HEADER + f"{A},00301,Later,9\n")
    db.delete_session(current["selected_session_ids"][0])
    assert adjust(client).status_code == 200
    for slot in finish(client, report(client), [0, 1]):
        assert (only(slot)["origin"], only(slot)["instructor"]) == ("continuity", "00302")


def test_one_run_csv_is_exclusive_and_never_saved(client):  # noqa: F811
    db.import_history_csv(HEADER + f"{A},00301,Winter,3\n{B},00301,Winter,3\n")
    before = db.load_historical_pairings_csv()
    results = []
    for rows in ([A, "09999"], ["09999", A]):
        text = HEADER + "".join(f"{sid},00302,Fall,5\n" for sid in rows)
        current = start(client, roster([1, 1]), text)
        assert current["history_summary"]["covered"] == 1 and current["history_summary"]["source"] == "csv"
        first, second = finish(client, current, [0, 1])
        assert (only(first)["origin"], only(first)["instructor"]) == ("continuity", "00302")
        # The second swimmer has saved history only. It must not fill the gap.
        assert only(second)["origin"] != "continuity" and not only(second)["history"]
        results.append([only(s)["instructor"] for s in (first, second)])
        assert db.load_historical_pairings_csv() == before
    assert results[0] == results[1]
    assert start(client, roster([1, 1]))["history_source"] == "database"


def test_no_history_and_an_empty_database_are_explained(client):  # noqa: F811
    empty = start(client, roster([1]))
    assert empty["history_summary"]["message"].startswith("Saved history is empty.")
    slot, = finish(client, empty, [0])
    assert slot["assigned_groups"] == 1 and only(slot)["origin"] != "continuity"
    db.import_history_csv(HEADER + f"{A},00302,Winter,3\n")
    none = start(client, roster([1]), history_source="none")
    assert none["history_summary"]["message"].startswith("No history was chosen.")
    slot, = finish(client, none, [0])
    assert only(slot)["origin"] != "continuity" and not only(slot)["history"]


def test_corrections_and_exclusions_affect_only_their_slots(client):  # noqa: F811
    db.import_history_csv(HEADER + f"{A},00302,Winter,3\n{B},00302,Winter,3\n")
    bundle = edit(roster([1, 1]), PAIRINGS_FILE, lambda rows: rows.append([B, "09997", "00301", "", "Autumn", "archived"]))
    current = start(client, bundle)
    link = rows_of(client)[B, "00301", "Autumn"]
    assert (link["state"], link["evidence"]) == ("link", "archive link only")
    before = finish(client, current, [0, 1])
    drop = dict(swimmer_id=B, instructor_id="00302", session="Winter", action="exclude")
    count = dict(swimmer_id=B, instructor_id="00301", session="Autumn", action="count", count="4")
    assert adjust(client, history=[drop, count]).status_code == 200
    after = report(client)
    assert after["slots"][0]["results"] == before[0]["results"] and not after["slots"][1].get("results")
    _, second = finish(client, after, [1])
    assert (only(second)["origin"], only(second)["instructor"]) == ("continuity", "00301")
    # Nothing was written, and undoing both returns to the saved evidence.
    assert "Autumn" not in db.load_historical_pairings_csv()
    assert adjust(client, history=[dict(drop, action="reset"), dict(count, action="reset")]).status_code == 200
    assert not report(client)["history_edits"]
    for bad in (dict(count, swimmer_id="09999"), dict(count, count="0"), dict(count, count="x"), dict(count, session=" ")):
        assert adjust(client, history=[bad]).status_code == 400


def test_results_never_become_teaching_history(client):  # noqa: F811
    db.import_history_csv(HEADER + f"{A},00302,Winter,3\n")
    before = db.load_historical_pairings_csv()
    base = "/api/weekly/" + start(client, roster([1]))["id"]
    slot, = finish(client, report(client), [0])
    scope = {"0": list(slot["results"])}
    apply(client, base, propose(client, base, "manual", scope, instructor="00301"))
    acknowledge = propose(client, base, "acknowledge", scope, issue="all")
    if acknowledge["eligible"]:
        apply(client, base, acknowledge)
    assert apply(client, base, propose(client, base, "finalize", scope))[0]["finalized"]
    assert client.get(base + "/history-corrections").json() == {"outcomes": []}
    assert db.load_historical_pairings_csv() == before


def evidence(services):
    """The counts the solver job actually froze, by swimmer."""
    details = json.loads((Path(services.state.last_job_dir) / "history_evidence.json").read_text())
    return {sid: facts.get("counts") for sid, facts in details.items()}


def backups(services):
    """The same for past instructors who are not protected, by swimmer and instructor."""
    details = json.loads((Path(services.state.last_job_dir) / "history_evidence.json").read_text())
    return {sid: {iid: past["counts"] for iid, past in facts.get("backups", {}).items()} for sid, facts in details.items()}


def test_single_run_defaults_to_saved_history_and_releases_the_csv(tmp_path, monkeypatch):
    services, api, _ = ready_run(tmp_path, monkeypatch)
    assert not services.state.settings["last_selected_files"]["historical_pairings"]
    db.import_history_csv(HEADER + "00101,00302,Winter,3\n00102,00302,Winter,3\n")

    def run(**body):
        result = api.post("/api/generate", json={"assignment_choice": "reassign", **body})
        assert result.status_code == 200, result.text
        return result.json()

    done = run()
    assert done["history"]["source"] == "database" and done["matches"][0]["match_type"] == "continuity"
    override = tmp_path / "one_run.csv"
    override.write_text(HEADER + "00101,00302,Fall,9\n")
    services.state.settings["last_selected_files"]["historical_pairings"] = str(override)
    before = db.load_historical_pairings_csv()
    done = run()
    # The CSV covers one partner only. Saved history must not fill in the other.
    assert done["history"]["source"] == "csv" and backups(services) == {"00101": {"00302": {"reported": 9}}}
    assert db.load_historical_pairings_csv() == before and override.exists()
    restarted = json.loads(services.paths.settings_path.read_text())["last_selected_files"]
    assert not restarted["historical_pairings"]
    assert run()["history"]["source"] == "database"
    assert run(history_source="none")["matches"][0]["match_type"] != "continuity"


def test_failed_run_keeps_the_chosen_csv(tmp_path, monkeypatch):
    services, api, _ = ready_run(tmp_path, monkeypatch)
    path = tmp_path / "bad.csv"
    path.write_text(HEADER + "00101,00302,Fall,none\n")
    services.state.settings["last_selected_files"]["historical_pairings"] = str(path)
    assert api.post("/api/generate", json={"assignment_choice": "reassign"}).status_code == 400
    assert services.state.settings["last_selected_files"]["historical_pairings"] == str(path)


def test_single_run_review_corrects_and_excludes_without_saving(tmp_path, monkeypatch):
    services, api, _ = ready_run(tmp_path, monkeypatch)
    db.import_history_csv(HEADER + "00101,00302,Winter,3\n00102,00302,Winter,3\n09999,00302,Winter,3\n")
    before = db.load_historical_pairings_csv()
    edits = [dict(swimmer_id="00102", instructor_id="00302", session="Winter", action="exclude")]
    listed = api.post("/api/history/relationships", json=dict(history_source="database", history_edits=edits)).json()
    assert [(r["swimmer_id"], r["action"]) for r in listed["rows"] if r["session"] == "Winter"] == [
        ("00101", ""), ("00102", "exclude")]
    result = api.post("/api/generate", json=dict(assignment_choice="reassign", history_source="database", history_edits=edits))
    assert result.status_code == 200 and backups(services) == {"00101": {"00302": {"reported": 3}}}
    folder = Path(services.state.last_job_dir) / "inputs"
    manifest = json.loads((folder / "manifest.json").read_text())
    assert manifest["history"]["edits"][0]["swimmer_id"] == "00102"
    assert len(list(csv.DictReader(io.StringIO((folder / "stored_history.csv").read_text())))) >= 3
    edits[0].update(action="count", count="0")
    assert api.post("/api/generate", json=dict(history_source="database", history_edits=edits)).status_code in (400, 422)
    assert db.load_historical_pairings_csv() == before


def test_unavailable_database_is_reported_and_no_history_still_runs(client, monkeypatch):  # noqa: F811
    def broken(ids=None):
        raise OSError("private detail")

    monkeypatch.setattr(db, "history_snapshot", broken)
    result = client.post("/api/weekly/preview", data={"mode": "shared", "choice": "reassign"},
                         files={"bundle": ("test.json", roster([1])), "profiles": ("pool.csv", POOL)})
    assert result.status_code == 400 and "history database" in result.json()["error"] and "private" not in result.text
    slot, = finish(client, start(client, roster([1]), history_source="none"), [0])
    assert slot["assigned_groups"] == 1


def test_default_skips_terms_that_hold_only_proposals(tmp_path):
    TestClient(server.create_app(_test_services(tmp_path)))
    db.save_session_pairings([dict(swimmer_1_id=A, instructor_id="00301", class_id="1")], "Proposed")
    db.import_history_csv(HEADER + f"{A},00302,Winter,3\n")
    text, sessions = db.history_snapshot()
    assert [s["label"] for s in sessions] == ["Winter"] and "00301" not in text


def test_preview_helper_uses_saved_history(client):  # noqa: F811
    preview(client, roster([1]))
    assert report(client)["history_source"] == "database"


def test_selected_corrections_are_saved_once_and_survive_restart(client):  # noqa: F811
    db.import_history_csv(HEADER + f"{A},00302,Winter,3\n", origin="staff")
    base = "/api/weekly/" + start(client, roster([1, 1]))["id"]
    keys = [[A, "00302", "Winter"], [B, "00301", "Autumn"]]
    assert adjust(client, history=[dict(swimmer_id=s, instructor_id=i, session=t, action="count", count="8")
                                   for s, i, t in keys]).status_code == 200
    base = "/api/weekly/" + report(client)["id"]
    slots = finish(client, report(client), [0, 1])
    assert only(slots[0])["origin"] == "continuity"
    for i, slot in enumerate(slots):
        apply(client, base, propose(client, base, "finalize", {str(i): list(slot["results"])}))
    # Finalizing saves nothing by itself.
    assert "Autumn" not in db.load_historical_pairings_csv()
    summary = client.get(base + "/history-corrections").json()["outcomes"]
    assert [(o["swimmer_id"], o["status"]) for o in summary] == [(A, "conflict"), (B, "new")]

    def save(selected, decisions=None, version=None):
        return client.post(base + "/history-corrections", json=dict(
            version=version or report(client)["version"], selected=selected, decisions=decisions or {}))

    assert save(keys, version="old").status_code == 409
    assert save([[A, "00301", "Fall"]]).status_code == 400
    saved = save([keys[1]]).json()["outcomes"]
    assert [o["status"] for o in saved] == ["conflict", "duplicate"]
    assert f"{A},00302,Winter,3" in db.load_historical_pairings_csv()
    # Choosing an undecided conflict without a decision keeps the stored count.
    assert save([keys[0]]).json()["outcomes"][0]["status"] == "conflict"
    assert summary[0]["verified"]
    assert save([keys[0]], {summary[0]["id"]: "incoming"}).json()["outcomes"][0]["status"] == "conflict"
    assert save([keys[0]], {summary[0]["id"]: "confirm_verified"}).json()["outcomes"][0]["status"] == "duplicate"
    path = db._db_path
    db.init_db(path)
    text = db.load_historical_pairings_csv()
    assert f"{A},00302,Winter,8" in text and f"{B},00301,Autumn,8" in text and text.count("\n") == 3


def test_review_correction_is_offered_and_exclusion_is_not(client):  # noqa: F811
    db.import_history_csv(HEADER + f"{A},00302,Winter,3\n{B},00302,Winter,3\n")
    start(client, roster([1, 1]))
    slots = finish(client, report(client), [0, 1])
    base = "/api/weekly/" + report(client)["id"]
    for index, sid, value in ((0, A, "00301, Spring, 5"), (1, B, "")):
        scope = {str(index): list(slots[index]["results"])}
        apply(client, base, propose(client, base, "correct", scope, swimmer=sid, field="history", value=value))
    offered = client.get(base + "/history-corrections").json()["outcomes"]
    assert [(o["swimmer_id"], o["instructor_id"], o["session"], o["incoming"]) for o in offered] == [
        (A, "00301", "Spring", "5 reported lessons")]
