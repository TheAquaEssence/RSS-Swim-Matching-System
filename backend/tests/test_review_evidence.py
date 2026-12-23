"""The evidence behind reviewed bookings comes from the inputs of the run, and reading it changes nothing."""

import json

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter

from backend import db, server
from backend import review_contracts as wire
from backend.jackrabbit_bundle import PAIRINGS_FILE
from backend.tests.roster_support import _test_services
from backend.tests.test_booking_scope import adjust, client, edit, report  # noqa: F401
from backend.tests.test_history_runs import finish, only, start
from backend.tests.test_review_actions import apply, propose
from backend.tests.test_slot_quality import generate as run_single
from backend.tests.test_slot_selection import generate, preview, roster, selection

A, B = "01000000", "01001000"
EVENTS = "swimmer_id,instructor_id,session,num_sessions,history_version,evidence,slot_start,role,class_id\n"


def read(client, week=None, version=None):  # noqa: F811
    week = week or report(client)
    return client.get(f"/api/weekly/{week['id']}/review-evidence", params={"version": version or week["version"]})


def checked(client, week=None):  # noqa: F811
    result = read(client, week)
    assert result.status_code == 200, result.text
    assert result.headers["cache-control"] == "no-store"
    return TypeAdapter(wire.ReviewEvidence).validate_json(result.content, strict=True)


def swimmers(found):
    return {s["swimmer_id"]: s for slot in found["slots"] for group in slot["bookings"].values() for s in group}


def lesson(iid, day, *, term="Fall", kind="actual", role="regular"):
    return f"{A},{iid},{term},,1,{kind},2026-{day}T09:00,{role},\n"


def link(iid, term):
    return f"{A},{iid},{term},,1,enrollment,,,0901\n"


def reported(iid, term, count):
    return f"{A},{iid},{term},{count},1,reported,,,\n"


@pytest.mark.parametrize("rows,state,instructor,says", [
    ([reported("00302", "Winter", 3)], "confirmed", "00302", "current instructor"),
    ([lesson("00301", "03-02"), lesson("00302", "09-07"), lesson("00302", "09-14")], "confirmed", "00302", "current"),
    ([reported("00302", "Fall", 20), reported("00301", "Old", 4)], "disputed", None, "Ambiguous"),
    ([link("00302", "Fall")], "unverified", None, "Insufficient"),
    ([link("00302", "Fall"), link("00301", "Fall")], "disputed", None, "Ambiguous"),
    ([lesson("00302", "03-02"), lesson("00302", "06-01", term="Winter", kind="missed"),
      lesson("00302", "09-07", term="Spring", kind="missed")], "inactive", None, "Two or more missed terms"),
    ([lesson("00302", "09-07", role="cover")], "inactive", None, "Only cover lessons"),
    ([lesson("00302", "09-07", kind="missed")], "inactive", None, "Only missed terms"),
    ([], "absent", None, "no record of this swimmer"),
])
def test_every_history_state_matches_the_run(client, rows, state, instructor, says):  # noqa: F811
    # Another swimmer keeps the file nonempty when this one has no history.
    slot, = finish(client, start(client, roster([1]), EVENTS + "09999,00301,Fall,2,1,reported,,,\n" + "".join(rows)), [0])
    found = checked(client)
    swimmer = swimmers(found)[A]
    history = swimmer["history"]
    assert (history["state"], history["instructor_id"]) == (state, instructor)
    assert says in history["explanation"]
    assert len(history["records"]) == len({row.split(",")[1:3].__str__() for row in rows})
    # The state shown here and the continuity the matcher used come from one reduction.
    used = only(slot)["history"].get(A, {})
    assert used.get("instructor_id") == instructor
    assert history["counts"] == used.get("counts", {})
    assert found["source"] == "csv"
    assert "09999" not in json.dumps(found)


def test_chronology_covers_and_instructor_names(client):  # noqa: F811
    rows = [lesson("00301", "03-02", term="Spring"), lesson("00302", "09-07"), lesson("00302", "09-14"),
            lesson("00309", "09-21", role="cover")]
    finish(client, start(client, roster([1]), EVENTS + "".join(rows)), [0])
    found = checked(client)
    history = swimmers(found)[A]["history"]
    assert history["ordered"] and [r["instructor_id"] for r in history["records"]] == ["00309", "00302", "00301"]
    cover, current, _ = history["records"]
    assert cover["covers"] == 1 and current["covers"] == 0
    assert (current["first"], current["last"]) == ("2026-09-07T09:00", "2026-09-14T09:00")
    assert current["evidence"] == "2 dated actual lessons"
    assert found["instructors"]["00302"]["supplied"] and found["instructors"]["00302"]["name"]
    # Someone who has left is identified by ID. Nothing else is assumed about them.
    assert found["instructors"]["00309"] == dict(name="", supplied=False, captain=False, qualifications=[],
                                                unrecorded=["Babies", "Adults", "Adapted needs"], colors=[], styles=[])
    # One undated count leaves the order unknown.
    finish(client, start(client, roster([1]), EVENTS + reported("00302", "Winter", 3)), [0])
    assert not swimmers(checked(client))[A]["history"]["ordered"]


def test_archive_links_exclusions_and_staff_counts(client):  # noqa: F811
    db.import_history_csv("swimmer_id,instructor_id,session,num_sessions\n" + f"{B},00302,Winter,3\n")
    bundle = edit(roster([1, 1]), PAIRINGS_FILE, lambda rows: rows.append([A, "09997", "00301", "", "Autumn", "archived"]))
    finish(client, start(client, bundle), [0, 1])
    history = swimmers(checked(client))[A]["history"]
    assert history["state"] == "unverified" and history["records"][0]["state"] == "link"
    drop = dict(swimmer_id=B, instructor_id="00302", session="Winter", action="exclude")
    count = dict(swimmer_id=A, instructor_id="00301", session="Autumn", action="count", count="4")
    assert adjust(client, history=[drop, count]).status_code == 200
    finish(client, report(client), [0, 1])
    found = checked(client)
    first, second = (swimmers(found)[sid]["history"] for sid in (A, B))
    assert first["state"] == "confirmed" and first["records"][0]["corrected"]
    assert second["state"] == "absent" and "Staff removed" in second["explanation"]
    assert [r["state"] for r in second["records"]] == ["excluded"]


def test_no_history_is_not_the_same_as_no_record(client):  # noqa: F811
    finish(client, start(client, roster([1]), history_source="none"), [0])
    found = checked(client)
    assert found["source"] == "none"
    assert "No history was chosen" in swimmers(found)[A]["history"]["explanation"]


def test_profile_needs_and_corrections_per_booking(client):  # noqa: F811
    base, slots = preview(client, roster([1, 1]))
    generate(client, base, selection(slots, [0, 1]))
    before = swimmers(checked(client))[A]
    assert before["name"] and before["personality"] is None
    apply(client, base, propose(client, base, "correct", {"0": ["000000"]}, swimmer=A, field="dob", value="2024-08-01"))
    after = swimmers(checked(client))[A]
    assert (after["dob"], after["age_source"], after["needs"][0]) == ("2024-08-01", "dob", "baby")
    assert after["age_months"] == 25 and after["corrected"] == ["dob"]
    apply(client, base, propose(client, base, "correct", {"0": ["000000"]}, swimmer=A,
                                field="swimmer_type_id", value="2"))
    assert swimmers(checked(client))[A]["personality"] == "The Fearless/Energetic"


def test_reading_is_scoped_to_the_current_version_and_writes_nothing(client, tmp_path):  # noqa: F811
    finish(client, start(client, roster([1, 1])), [0])
    week = report(client)
    before = {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()}
    found = checked(client)
    # Only bookings with results are explained.
    assert [slot["index"] for slot in found["slots"]] == [0]
    assert {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()} == before
    assert report(client) == week
    assert read(client, version="0" * 32).status_code == 409
    assert client.get(f"/api/weekly/job_{'0' * 32}/review-evidence", params={"version": week["version"]}).status_code == 409
    confirmed = next(path for path in before if path.name == "confirmed.csv")
    confirmed.write_bytes(before[confirmed] + b"\n")
    changed = read(client)
    assert changed.status_code == 409 and changed.json() == {"error": "Inputs changed. Preview the import again."}


def test_saved_results_stay_readable_after_a_restart(client, tmp_path):  # noqa: F811
    finish(client, start(client, roster([1]), EVENTS + reported("00302", "Winter", 3)), [0])
    before = checked(client)
    reopened = TestClient(server.create_app(_test_services(tmp_path)))
    assert report(reopened)["readonly"]
    # A run saves its result before it takes its last version, so only that may differ.
    assert dict(checked(reopened), version=before["version"]) == before


def test_standalone_result(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "GENERATE_RATE_LIMIT_SECONDS", 0)
    single, job, _, _ = run_single(tmp_path / "single", [("001", "01,02", "Fall")], "18", history="cover")
    week = single.post("/api/weekly/from-run/" + job.name).json()
    found = checked(single, week)
    first, second = found["slots"][0]["bookings"]["001"]
    assert (first["swimmer_id"], first["name"], first["age_months"]) == ("01", "Test Sample", 96)
    assert first["history"]["state"] == "inactive" and second["history"]["state"] == "absent"
    # The unknown type is not an assessment.
    assert first["personality"] and second["personality"] is None
    assert found["instructors"]["032"]["name"] == "Other Coach"

