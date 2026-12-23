"""Instructor evidence merged by Staff ID and field, and incomplete profiles that stay eligible."""

import csv
import io

import pytest
from fastapi.testclient import TestClient

from backend import server
from backend.services.instructor_pool import merge_profile
from backend.tests.roster_support import _test_services
from backend.tests.test_booking_scope import adjust, exported, report, v3
from backend.tests.test_eligibility_review import people, run
from backend.tests.test_review_actions import propose
from backend.tests.test_slot_selection import POOL, generate, preview

HEADER = POOL.splitlines()[0].split(",")
SAVED = dict(first_name="Robin", last_name="Coach", primary_color_id="1", secondary_color_id="2",
             primary_style_id="1", secondary_style_id="2", can_teach_babies="1", can_teach_adults="", can_teach_adapted="0")


def staff(*rows):
    base = dict(zip(HEADER, POOL.splitlines()[1].split(","), strict=True))
    out = io.StringIO()
    writer = csv.DictWriter(out, HEADER, lineterminator="\n")
    writer.writeheader()
    writer.writerows({**base, **row} for row in rows)
    return out.getvalue()


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "GENERATE_RATE_LIMIT_SECONDS", 0)
    services = _test_services(tmp_path)
    return TestClient(server.create_app(services)), services.repository


def options(slots, levels=None):
    return {"slots": {"0": dict(default="reassign", bookings={}, levels=levels or {})}}


def test_blanks_fill_values_stay_and_explicit_no_is_a_value():
    incoming = dict(first_name=" robin ", last_name="", primary_color_id="4", secondary_color_id="",
                    primary_style_id="1", secondary_style_id="99", can_teach_babies="No", can_teach_adults="no",
                    can_teach_adapted="Yes")
    traits = {"color": {"1", "2", "4"}, "style": {"1", "2"}}
    profile, filled, conflicts = merge_profile(incoming, SAVED, traits)
    assert profile["first_name"] == "Robin" and profile["last_name"] == "Coach"
    assert filled == {"can_teach_adults": "0"}
    assert {c["field"]: (c["stored"], c["incoming"], c["applied"]) for c in conflicts} == {
        # A dispute applies No whichever source says it, and other fields keep the saved value.
        "primary_color_id": ("1", "4", "1"), "can_teach_babies": ("1", "0", "0"), "can_teach_adapted": ("0", "1", "0"),
    }
    profile, _, _ = merge_profile(incoming, SAVED, traits, {"can_teach_adapted": "incoming", "can_teach_babies": "stored",
                                                            "primary_color_id": "incoming"})
    assert (profile["can_teach_adapted"], profile["can_teach_babies"], profile["primary_color_id"]) == ("1", "1", "4")


def test_placeholder_rows_are_never_evidence():
    marked = dict(SAVED, used_default_profile="1", profile_source="1")
    assert not any(merge_profile({}, marked)[0][f] for f in ("primary_color_id", "can_teach_babies"))
    partial = dict(SAVED, used_default_profile="1", profile_source="2")
    assert merge_profile({}, partial)[0]["primary_color_id"] == "1"


def test_conflict_stays_restrictive_until_staff_choose_then_saves_with_undo(workspace):
    client, repository = workspace
    repository.apply_instructors_import(
        staff(dict(instructor_id="00300", can_teach_adapted="0", primary_style_id="")), ["00300"])
    before = repository.get_instructor("00300")
    file = staff(dict(instructor_id="00300", can_teach_adapted="1"), dict(instructor_id="00301", can_teach_adapted="0"))
    bundle = people(v3([{}]), s101=dict(special_needs="captured"))
    base, slots = preview(client, bundle, file, saved=True)
    review = {item["instructor_id"]: item for item in report(client)["staff_review"]}
    conflict, = review["00300"]["conflicts"]
    assert conflict["applied"] == "0" and conflict["choice"] == ""
    assert review["00300"]["filled"] == {"primary_style_id": "1"} and "00301" not in review
    done = generate(client, base, options(slots))
    assert not done[0]["results"]["000201"]["instructor"]
    assert repository.get_instructor("00300") == before

    assert adjust(client, profiles={"00301": {"can_teach_adapted": "incoming"}}).status_code == 400
    response = adjust(client, profiles={"00300": {"can_teach_adapted": "incoming"}})
    assert response.status_code == 200, response.text
    # The resolved permission changes eligibility, so the earlier result needs generating again.
    assert response.json()["replaced"] == 1 and not response.json()["slots"][0].get("results")
    assert repository.get_instructor("00300") == before
    base = "/api/weekly/" + report(client)["id"]
    done = generate(client, base, options(slots))
    assert done[0]["results"]["000201"]["instructor"] == "00300"

    assert adjust(client, save_profiles=True).status_code == 200
    saved = repository.get_instructor("00300")
    assert (saved["can_teach_adapted"], saved["primary_style_id"], saved["needs_update"]) == (1, "1", False)
    assert repository.get_instructor("00301") is None
    assert not report(client)["staff_review"]
    repository.undo_instructors_import()
    undone = repository.get_instructor("00300")
    assert (undone["can_teach_adapted"], undone["primary_style_id"]) == (0, before["primary_style_id"])


def test_saved_only_staff_never_join_the_pool(workspace):
    client, repository = workspace
    repository.apply_instructors_import(staff(*(dict(instructor_id=f"0030{n}") for n in range(3))),
                                        ["00300", "00301", "00302"])
    preview(client, v3([{}, {}]), "instructor_id\n00301\n", saved=True)
    assert report(client)["pool"] == ["00301"]


def test_missing_adult_permission_alone_does_not_block_a_baby(workspace):
    client, _ = workspace
    bundle = people(v3([{}, {}]), s101=dict(dob="2025-05-01", age=1), s102=dict(dob="1990-05-01", age=36))
    _, slots = run(client, bundle, staff(dict(instructor_id="00300", can_teach_babies="1", can_teach_adults="",
                                              can_teach_adapted="")))
    results = slots[0]["results"]
    assert results["000201"]["instructor"] == "00300"
    assert not results["000202"]["instructor"] and "Permission unknown" in results["000202"]["reason"]


def test_missing_traits_keep_the_pair_visible_unscored_and_reviewable(workspace):
    client, _ = workspace
    bundle = v3([dict(size=2, members=["000101", "000102"])])
    file = staff(dict(instructor_id="00300", secondary_style_id=""))
    base, slots = run(client, bundle, file)
    booking = slots[0]["results"]["000201"]
    assert booking["instructor"] == "00300" and booking["score"] is None
    assert [m["score"] for m in booking["members"]] == [None, None]
    fits = [i["text"] for i in booking["issues"] if i["code"].startswith("fit/")]
    assert len(fits) == 2 and all("colours and styles" in text for text in fits)
    assert slots[0]["score_summary"]["average_compatibility"] is None
    assert propose(client, base, "finalize", {"0": ["000201"]})["eligible"]
    assert all(row["instructor_id"] == "00300" for row in exported(client))
    assert client.get("/api/weekly").json()["staff_review"][0]["missing"] == ["secondary_style_id"]


def test_import_preview_never_offers_to_clear_saved_values(workspace):
    client, repository = workspace
    full = staff(dict(instructor_id="00300", is_team_captain="1"))
    repository.apply_instructors_import(full, ["00300"])
    before = repository.get_instructor("00300")
    sparse = "instructor_id,first_name,last_name,primary_color_id,can_teach_babies\n00300,Robin,,2,\n"
    changes = repository.preview_instructors_import(sparse)["changed"]
    assert [c["field"] for item in changes for c in item["changes"] if c["field"] != "first_name"] == ["primary_color_id"]
    repository.apply_instructors_import(sparse, ["00300"])
    after = repository.get_instructor("00300")
    assert after["primary_color_id"] == "2"
    assert all(after[f] == before[f] for f in ("last_name", "can_teach_babies", "is_team_captain", "primary_style_id"))
    assert after["needs_update"] is False
