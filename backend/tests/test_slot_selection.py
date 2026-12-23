import csv
import io

import pytest
from fastapi.testclient import TestClient

from backend import server
from backend.jackrabbit_bundle import CLASSES_FILE, PAIRINGS_FILE, STUDENTS_FILE
from backend.tests.roster_support import _complete_files, _csv_text, _test_services, _v2_students, make_bundle
from backend.tests.test_weekly_workspace import PROFILES

POOL = PROFILES.splitlines()[0] + "\n" + "".join(
    PROFILES.splitlines()[1].replace("00302", f"003{i:02}") + "\n" for i in range(5)
)


def roster(sizes, *, stagger=False, existing=False):
    files = _complete_files()
    header, student = csv.reader(io.StringIO(_v2_students("blank", "blank", notes="")))
    students = [header]
    classes, links = [], []
    for index, size in enumerate(sizes):
        start = 960 + index * (15 if stagger else 30)
        for n in range(size):
            cid = f"00{index}{n:03}"
            sid = "01" + cid
            students.append([sid, *student[1:]])
            iid = f"003{n:02}" if existing else ""
            classes.append([cid, "Lesson", iid, "", "Mon", f"{start//60}:{start%60:02}",
                            f"{(start+30)//60}:{(start+30)%60:02}", "Pool", "Active",
                            "Fall", "9/1/2026", "12/1/2026", "RSS", "1", "2"])
            links.append([sid, cid, "", "", "", "active"])
    text = io.StringIO()
    csv.writer(text).writerows(students)
    files[STUDENTS_FILE] = text.getvalue()
    files[CLASSES_FILE] = _csv_text(CLASSES_FILE, classes)
    files[PAIRINGS_FILE] = _csv_text(PAIRINGS_FILE, links)
    return make_bundle(version=2, files=files)


def preview(client, bundle, profiles=POOL, saved=False):
    response = client.post("/api/weekly/preview", data={
        "mode": "shared", "choice": "reassign", "profileSource": "saved" if saved else "file",
    }, files={"bundle": ("test.json", bundle), "profiles": ("pool.csv", profiles)})
    assert response.status_code == 200, response.text
    return "/api/weekly/" + response.json()["id"], response.json()["slots"]


def selection(slots, indices, default="reassign"):
    return {"slots": {str(i): dict(default=default, bookings={}, levels={
        sid: [dict(status="current", level=4)] for sid in slots[i]["levels"]
    }) for i in indices}}


def generate(client, base, options):
    review = client.post(base + "/choices", json=options)
    assert review.status_code == 200, review.text
    body = {"confirmed": True, "revision": review.json()["revision"]}
    result = client.post(base + "/run", json=body)
    assert result.status_code == 200, result.text
    return client.get("/api/weekly").json()["slots"]


def test_shared_capacity_and_standalone(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "GENERATE_RATE_LIMIT_SECONDS", 0)
    client = TestClient(server.create_app(_test_services(tmp_path)))
    bundle = roster([3, 5, 6])
    base, slots = preview(client, bundle)
    assert client.post(base + "/run").status_code == 409
    done = generate(client, base, selection(slots, range(3)))
    assert [s["assigned_groups"] for s in done] == [3, 5, 5], done
    stats = done[2]["score_summary"]
    assert stats["shortage"]["term"] == "Fall"
    assert stats["average_compatibility"] is None
    assert stats["unassessed_swimmers"] == 5
    combined = [client.get(f"{base}/{i}.csv").text for i in range(3)]
    for i in range(3):
        base, slots = preview(client, bundle)
        generate(client, base, selection(slots, [i]))
        assert client.get(f"{base}/{i}.csv").text == combined[i]


def test_staggered_and_retained(tmp_path):
    client = TestClient(server.create_app(_test_services(tmp_path)))
    base, slots = preview(client, roster([1, 1, 1], stagger=True))
    assert slots[1]["overlaps"] == [0, 2]
    assert client.post(base + "/choices", json=selection(slots, range(3))).status_code == 400
    done = generate(client, base, selection(slots, [0, 2]))
    assert [s["status"] for s in done] == ["complete", "unprocessed", "complete"]
    assert client.post(base + "/choices", json=selection(slots, [1])).status_code == 400


def test_mixed_and_stale(tmp_path, monkeypatch):
    services = _test_services(tmp_path)
    monkeypatch.setattr(services.repository, "export_instructors_solver_csv", lambda: POOL)
    client = TestClient(server.create_app(services))
    base, slots = preview(client, roster([2], existing=True), saved=True)
    options = selection(slots, [0], "keep")
    options["slots"]["0"]["bookings"]["000001"] = "reassign"
    review = client.post(base + "/choices", json=options).json()
    assert review["totals"]["locked"] == 1
    body = dict(confirmed=True, revision=review["revision"])
    monkeypatch.setattr(services.repository, "export_instructors_solver_csv", lambda: POOL.replace("Robin", "New"))
    assert client.post(base + "/run", json=body).status_code == 409
    base, slots = preview(client, roster([2], existing=True), profiles=PROFILES.replace("00302", "00300") + POOL.splitlines()[2]+"\n")
    done = generate(client, base, options)
    assert done[0]["assigned_groups"] == 2, done
    rows = list(csv.DictReader(io.StringIO(client.get(base + "/0.csv").text)))
    assert {row["class_id"]: row["instructor_id"] for row in rows} == {
        "000000": "00300", "000001": "00301",
    }


@pytest.mark.parametrize("statuses,expected", [
    ([("current", 4), ("current", 4)], "4"), ([("completed", 4), ("current", 5)], "5"),
    ([("current", 5), ("current", 6)], ""), ([("completed", 5)], ""),
    ([("non-RSS", 4)], ""), ([], ""), ([("failed", 0), ("current", 5)], ""),
])
def test_level_evidence(statuses, expected):
    from backend.services.swimmer_review import current_level
    assert current_level([dict(status=s, level=n) for s, n in statuses])[0] == expected


def test_sixty_imported_locks_and_five_conflicts(tmp_path):
    import json
    bundle = json.loads(roster([100], existing=True))
    files = bundle["files"]
    classes = list(csv.reader(io.StringIO(files[CLASSES_FILE])))[1:]
    for row in classes[60:]:
        row[2] = ""
    files[CLASSES_FILE] = _csv_text(CLASSES_FILE, classes)
    students = list(csv.reader(io.StringIO(files[STUDENTS_FILE])))
    for row in students[56:58]:
        row[10] = "Synthetic support"
        row[12] = "captured"
    out = io.StringIO()
    csv.writer(out).writerows(students)
    files[STUDENTS_FILE] = out.getvalue()
    pool = PROFILES.splitlines()[0] + "\n" + "".join(
        PROFILES.splitlines()[1].replace("00302", f"003{i:02}")[:-1] + ("0" if i >= 55 else "1") + "\n"
        for i in range(57))
    client = TestClient(server.create_app(_test_services(tmp_path)))
    base, slots = preview(client, json.dumps(bundle), pool)
    options = selection(slots, [0], "keep")
    options["slots"]["0"]["bookings"]["000000"] = "reassign"
    response = client.post(base + "/choices", json=options)
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["totals"] == dict(existing=60, eligible=55, locked=54, blocked=5, selected=1)
    problems = report["slots"][0]["conflicts"]
    assert sum("qualification" in msg for msg in problems.values()) == 2
    assert sum("absent" in msg for msg in problems.values()) == 3
    assert client.post(base + "/run", json=dict(confirmed=True, revision=report["revision"])).status_code == 409


def test_unverified_level_held_and_failed_needs_require_adapted_staff(tmp_path):
    import json
    bundle = json.loads(roster([3]))
    students = bundle["files"][STUDENTS_FILE]
    bundle["files"][STUDENTS_FILE] = students.replace("blank,blank", "blank,failed", 1)
    client = TestClient(server.create_app(_test_services(tmp_path)))
    base, slots = preview(client, json.dumps(bundle))
    options = selection(slots, [0])
    options["slots"]["0"]["levels"]["01000001"] = []
    done = generate(client, base, options)
    assert done[0]["held"] == 1 and done[0]["assigned_groups"] == 2, done
    rows = list(csv.DictReader(io.StringIO(client.get(base + "/0.csv").text)))
    assert len(rows) == 3
    reasons = {r["class_id"]: r["match_reason"] for r in rows}
    assert next(r for r in rows if r["class_id"] == "000000")["instructor_id"]
    assert any("Data capture failed" in w for w in client.get("/api/weekly").json()["warnings"])
    assert "RSS unconfirmed" in reasons["000001"]


def test_different_terms_unsupported_and_uncertain(tmp_path):
    import json
    bundle = json.loads(roster([4]))
    files = bundle["files"]
    classes = list(csv.reader(io.StringIO(files[CLASSES_FILE])))[1:]
    classes[1][9:12] = ["Winter", "1/1/2027", "2/1/2027"]
    classes[2][12] = "Other"
    classes[3][9] = ""
    files[CLASSES_FILE] = _csv_text(CLASSES_FILE, classes)
    client = TestClient(server.create_app(_test_services(tmp_path)))
    base, slots = preview(client, json.dumps(bundle))
    assert sorted(s["status"] for s in slots) == ["blocked", "unprocessed", "unprocessed", "unsupported"]
    assert all(not slot.get("overlaps") for slot in slots)


def test_competing_locks_require_explicit_resolution(tmp_path):
    import json
    bundle = json.loads(roster([2], existing=True))
    files = bundle["files"]
    files[CLASSES_FILE] = files[CLASSES_FILE].replace("00301", "00300")
    client = TestClient(server.create_app(_test_services(tmp_path)))
    base, slots = preview(client, json.dumps(bundle))
    options = selection(slots, [0], "keep")
    report = client.post(base + "/choices", json=options).json()
    assert report["totals"]["blocked"] == 2
    assert report["totals"]["locked"] == 0
    options["slots"]["0"]["bookings"]["000001"] = "reassign"
    revised = client.post(base + "/choices", json=options).json()
    assert revised["totals"]["locked"] == 1 and not revised["totals"]["blocked"]
    assert client.post(base + "/run", json=dict(confirmed=True, revision=report["revision"])).status_code == 409


def test_older_exports_need_a_confirmed_level_even_when_the_class_names_one():
    from backend.services.swimmer_review import REVIEW_HEADERS, review_students
    student = dict.fromkeys(REVIEW_HEADERS, "") | dict(swimmer_id="001", skill_level="4")
    booking = dict(class_id="01", class_name="RSS 4 Monday", swimmer_1_id="001", swimmer_2_id="")
    row, = review_students([student], [booking])
    assert row["skill_level"] == "" and row["level_review"] == "current RSS unconfirmed"
    confirmed = {"001": [dict(status="current", level=5)]}
    row, = review_students([student], [booking], levels=confirmed)
    assert (row["skill_level"], row["level_source"], row["level_review"]) == ("5", "confirmed", "")


def test_missing_active_profile_does_not_erase_enrollment(tmp_path):
    import json
    bundle = json.loads(roster([1]))
    files = bundle["files"]
    files[STUDENTS_FILE] = files[STUDENTS_FILE].replace(",Active,", ",Inactive,")
    client = TestClient(server.create_app(_test_services(tmp_path)))
    base, slots = preview(client, json.dumps(bundle))
    done = generate(client, base, selection(slots, [0]))
    assert done[0]["held"] == 1, done
    row, = csv.DictReader(io.StringIO(client.get(base + "/0.csv").text))
    assert row["swimmer_1_id"] == "01000000" and not row["instructor_id"]
    assert "swimmer_record" in row["match_reason"]


def test_two_slots_share_one_frozen_history_selection(tmp_path, monkeypatch):
    import json

    services = _test_services(tmp_path)
    monkeypatch.setattr(server, "GENERATE_RATE_LIMIT_SECONDS", 0)
    client = TestClient(server.create_app(services))
    text = "swimmer_id,instructor_id,session,num_sessions\n"
    for sid in ("01000000", "01001000"):
        text += f"{sid},00302,Chosen,3\n{sid},00301,Other,12\n"
    ids = services.repository.import_history_csv(text)["ids"]
    for source in ("database", "none"):
        response = client.post("/api/weekly/preview", data={
            "mode": "shared", "choice": "reassign", "history_source": source,
            "selected_session_ids": json.dumps(ids[:1]),
        }, files={"bundle": ("test.json", roster([1, 1])), "profiles": ("pool.csv", POOL)})
        report = response.json()
        assert report["history_source"] == source
        if source == "database":
            services.repository.delete_session(ids[0])
        base = "/api/weekly/" + report["id"]
        generate(client, base, selection(report["slots"], [0, 1]))
        for i in range(2):
            row, = csv.DictReader(io.StringIO(client.get(f"{base}/{i}.csv").text))
            assert row["match_type"] == ("continuity" if source == "database" else "compatibility")
            if source == "database":
                assert row["instructor_id"] == "00302"
