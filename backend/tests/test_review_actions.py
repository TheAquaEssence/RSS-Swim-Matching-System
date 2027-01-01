import csv
import io
import json

import pytest
from fastapi.testclient import TestClient

from backend import db, server
from backend.jackrabbit_bundle import PAIRINGS_FILE
from backend.services.booking_review import issues_for, reconcile
from backend.tests.roster_support import _test_services
from backend.tests.test_slot_selection import generate, preview, roster, selection
from solvers.python_cpsat.engine.booking_scores import member_review, review_label


@pytest.mark.parametrize(
    "a,b,label",
    [
        (95, 45, "Priority review"),
        (45, None, "Priority review"),
        (50, 70, "Review suggested"),
        (70, 100, "Good match"),
    ],
)
def test_members(a, b, label):
    members = member_review(
        dict(
            type="pair",
            swimmer_1_score=a,
            swimmer_2_score=b,
            swimmer_1_id="01",
            swimmer_2_id="02",
            compatibility_score=61.1,
        )
    )
    assert review_label(members) == label
    if b is None:
        assert len(issues_for(dict(instructor_id="1", member_review=members))) == 2


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "GENERATE_RATE_LIMIT_SECONDS", 0)
    return TestClient(server.create_app(_test_services(tmp_path)))


def propose(client, base, action, scope, **options):
    report = client.get("/api/weekly").json()
    result = client.post(
        base + "/review", json=dict(version=report["version"], action=action, scope=scope, **options)
    )
    assert result.status_code == 200, result.text
    assert client.get("/api/weekly").json() == report
    return result.json()


def apply(client, base, proposal, accept=True):
    result = client.post(base + "/confirm", json=dict(token=proposal["token"], apply=accept))
    assert result.status_code == 200, result.text
    return result.json()["slots"]


def test_manual_cancel_apply_undo_and_finalize(client):
    base, slots = preview(client, roster([3, 1]))
    before = generate(client, base, selection(slots, range(2)))
    first = before[0]["results"]
    a, b, _ = first
    scope = {"0": [a]}
    move = dict(instructor=first[b]["instructor"])
    plan = propose(client, base, "manual", scope, **move)
    assert apply(client, base, plan, False) == before
    assert client.post(base + "/confirm", json=dict(token=plan["token"], apply=True)).status_code == 409
    changed = apply(client, base, propose(client, base, "manual", scope, **move))
    assert changed[0]["results"][a]["lock"] == "Manual choice"
    assert changed[0]["results"][a]["instructor"] == move["instructor"]
    assert not changed[0]["results"][b]["lock"]
    assert changed[1] == before[1]
    unlock = propose(client, base, "unlock", scope)
    assert unlock["slots"][0]["alternative"]
    assert apply(client, base, unlock, False) == changed
    assert apply(client, base, propose(client, base, "undo", {})) == before
    scope = {"0": list(first)}
    final = apply(client, base, propose(client, base, "finalize", scope))
    assert final[0]["finalized"] and not final[1]["finalized"]
    assert not propose(client, base, "regenerate", scope)["eligible"]
    assert len(list(csv.DictReader(io.StringIO(client.get(base + "/finalized.csv").text)))) == 3


def test_correction_scope_staleness_and_retry(client):
    bundle = json.loads(roster([1, 1, 1]))
    for n in (1, 2):
        bundle["files"][PAIRINGS_FILE] = bundle["files"][PAIRINGS_FILE].replace(f"0100{n}000", "01000000")
    base, slots = preview(client, json.dumps(bundle))
    options = selection(slots, range(3))
    generate(client, base, options)
    apply(client, base, propose(client, base, "correct", {"2": ["002000"]},
                                         swimmer="01000000", field="swimmer_type_id", value="1"))
    before = apply(client, base, propose(client, base, "regenerate", {"2": ["002000"]}))
    scope = {str(i): list(slot["results"]) for i, slot in enumerate(before)}
    plan = propose(
        client, base, "correct", scope, swimmer="01000000", field="swimmer_type_id", value="5", missing=True
    )
    assert plan["eligible"] == 2 and plan["fields"][2]["conflict"]
    stale = apply(client, base, plan)
    assert stale[2] == before[2] and stale[0]["stale"] and not stale[0]["invalid"]
    scope.pop("2")
    assert not propose(client, base, "finalize", scope)["eligible"]
    retry = propose(client, base, "regenerate", scope)
    assert apply(client, base, retry, False) == stale
    after = apply(client, base, propose(client, base, "regenerate", scope))
    assert after[2] == before[2]
    assert all(s["assigned_groups"] == 1 and not s["stale"] for s in after)


def test_selective_reopening():
    def warning(score):
        return dict(issues=[dict(code="fit", facts=["01", score], acknowledged=True, text="Priority")])

    old = {str(i): warning(45) for i in range(20)}
    new = {str(i): warning(25 if i < 3 else 45) for i in range(20)}
    for row in new.values():
        row["issues"][0]["acknowledged"] = False
    changes = reconcile(old, new)
    assert len(changes["preserved"]) == 17 and len(changes["reopened"]) == 3


def test_standalone_missing_term_alternative(tmp_path, monkeypatch):
    from backend.tests.test_slot_quality import generate as run

    monkeypatch.setattr(server, "GENERATE_RATE_LIMIT_SECONDS", 0)
    client, job, payload, _ = run(tmp_path / "single", [(f"00{i}", f"0{i},", "") for i in range(1, 4)], "123")
    result = client.post("/api/weekly/from-run/" + job.name)
    assert result.status_code == 200, result.text
    report = result.json()
    slot = report["slots"][0]
    tie = slot["score_summary"]["shortage"]
    assert not tie["term"] and len(tie["affected"]) == 3
    assert "reproducible draw using stable booking IDs" in tie["message"]
    base = "/api/weekly/" + report["id"]
    plan = client.post(
        base + "/review",
        json=dict(
            version=report["version"],
            action="manual",
            scope={"0": tie["open"]},
            instructor=payload["matches"][0]["instructor_id"],
        ),
    )
    assert plan.status_code == 200, plan.text
    changed = apply(client, base, plan.json())
    assert changed[0]["results"][tie["open"][0]]["instructor"]
    assert sum(not row["instructor"] for row in changed[0]["results"].values()) == 1


def test_30_edits_regenerate_only_12_slots(client, monkeypatch):
    from backend.services import review_actions

    bundle = json.loads(roster([3] * 13))
    from backend.tests.roster_support import _csv_text

    links = list(csv.reader(io.StringIO(bundle["files"][PAIRINGS_FILE])))[1:]
    for row in links:
        row[0] = "01000" + row[1][-3:]
    bundle["files"][PAIRINGS_FILE] = _csv_text(PAIRINGS_FILE, links)
    base, slots = preview(client, json.dumps(bundle))
    original = generate(client, base, selection(slots, range(13)))
    current = original
    for k, count in enumerate((12, 12, 6)):
        scope = {str(i): [f"00{i}{k:03}"] for i in range(count)}
        current = apply(
            client,
            base,
            propose(client, base, "correct", scope, swimmer=f"01000{k:03}", field="swimmer_type_id", value="5"),
        )
    assert sum(len(s["changes"]) for s in current) == 30
    assert sum(s["stale"] for s in current) == 12
    assert current[12] == original[12]
    scope = {str(i): list(s["results"]) for i, s in enumerate(current) if s["stale"]}
    calls = []
    solve = review_actions.solve

    def retry(root, settings, deps, slot):
        calls.append(slot["index"])
        if len(calls) == 1:
            raise ValueError("Retry failed")
        return solve(root, settings, deps, slot)

    monkeypatch.setattr(review_actions, "solve", retry)
    report = client.get("/api/weekly").json()
    request = dict(action="regenerate", version=report["version"], scope=scope)
    assert client.post(base + "/review", json=request).status_code == 400
    assert client.get("/api/weekly").json() == report
    after = apply(client, base, propose(client, base, "regenerate", scope))
    assert calls[1:] == list(range(12)) and after[12] == original[12]
    assert not any(s["stale"] for s in after)


def test_bulk_accept_and_finalize_independently(client):
    from backend.tests.test_slot_selection import POOL
    from backend.tests.test_weekly_workspace import PROFILES

    pool = POOL + "".join(PROFILES.splitlines()[1].replace("00302", f"003{i:02}") + "\n" for i in range(5, 8))
    from backend.jackrabbit_bundle import STUDENTS_FILE
    bundle = json.loads(roster([8, 8, 9, 1, 9]))
    stream = io.StringIO()
    rows = list(csv.reader(io.StringIO(bundle["files"][STUDENTS_FILE])))
    next(row for row in rows if row[0] == "01003000")[1] = ""
    csv.writer(stream).writerows(rows)
    bundle["files"][STUDENTS_FILE] = stream.getvalue()
    base, slots = preview(client, json.dumps(bundle), pool)
    options = selection(slots, range(5))
    before = generate(client, base, options)
    scope = {str(i): list(s["results"]) for i, s in enumerate(before)}
    routine = {str(i): list(before[i]["results"]) for i in range(3)}
    # Select 23 assignments and one shortage across three slots.
    routine["0"].pop()
    assessed = {
        k: [cid for cid in ids if before[int(k)]["results"][cid]["instructor"]] for k, ids in routine.items()
    }
    assessed["0"] = assessed["0"][3:]
    apply(client, base, propose(client, base, "acknowledge", assessed, issue="fit"))
    # Accepting still needs each evidence concern reviewed. Finalizing does not.
    apply(client, base, propose(client, base, "acknowledge", assessed, issue="support"))
    plan = propose(client, base, "accept", routine)
    assert plan["selected"] == 24 and plan["eligible"] == 20
    assert len(plan["excluded"]) == 4
    assert (
        sum(b["lock"] == "Confirmed" for s in apply(client, base, plan) for b in s["results"].values()) == 20
    )
    apply(client, base, propose(client, base, "acknowledge", {"2": routine["2"]}, issue="unassigned"))
    assert not propose(client, base, "finalize", {"0": routine["0"]})["eligible"]
    plan = propose(client, base, "finalize", scope)
    assert [s["index"] for s in plan["slots"]] == [0, 1, 2]
    final = apply(client, base, plan)
    assert [s["finalized"] for s in final] == [True, True, True, False, False]


def test_three_way_move_and_second_partner_check(client):
    from backend.tests.roster_support import _csv_text
    from backend.jackrabbit_bundle import CLASSES_FILE, STUDENTS_FILE
    from backend.tests.test_weekly_workspace import PROFILES

    bundle = json.loads(roster([4]))
    files = bundle["files"]
    classes = list(csv.reader(io.StringIO(files[CLASSES_FILE])))[1:4]
    files[CLASSES_FILE] = _csv_text(CLASSES_FILE, classes)
    links = list(csv.reader(io.StringIO(files[PAIRINGS_FILE])))[1:]
    links[3][1] = links[0][1]
    files[PAIRINGS_FILE] = _csv_text(PAIRINGS_FILE, links)
    header, *students = csv.reader(io.StringIO(files[STUDENTS_FILE]))
    # Each booking has two eligible edges. Whichever cycle wins, moving one
    # member to the other eligible instructor forces the entire cycle to turn.
    # A cannot teach babies, B cannot teach adults and C cannot teach adapted swimmers.
    for row, age in zip(students[1:3], ("1", "30")):
        row[5], row[6] = "", age
    out = io.StringIO()
    csv.writer(out).writerows([header, *students])
    files[STUDENTS_FILE] = out.getvalue()
    columns = PROFILES.splitlines()[0].split(",")

    def limited(line, field):
        values = line.split(",")
        for name in ("babies", "adults", "adapted"):
            values[columns.index("can_teach_" + name)] = "0" if name == field else "1"
        return ",".join(values)

    pool = (
        PROFILES.splitlines()[0]
        + "\n"
        + "".join(
            limited(PROFILES.splitlines()[1].replace("00302", f"0030{i}").replace("Robin", name), field) + "\n"
            for i, (name, field) in enumerate(zip("ABC", ("babies", "adults", "adapted")))
        )
    )
    base, slots = preview(client, json.dumps(bundle), pool)
    generate(client, base, selection(slots, [0]))
    for sid, cid in ((links[0][0], "000000"), (links[1][0], "000001"), (links[2][0], "000002")):
        apply(client, base, propose(client, base, "correct", {"0": [cid]},
                                    swimmer=sid, field="has_special_needs", value="0"))
    whole = {"0": ["000000", "000001", "000002"]}
    before = apply(client, base, propose(client, base, "regenerate", whole))
    prior = before[0]["results"]
    scope = {"0": ["000000"]}
    version = client.get("/api/weekly").json()["version"]
    unsafe = dict(version=version, action="manual", scope=scope, instructor="00302")
    assert client.post(base + "/review", json=unsafe).status_code == 400
    other = ({"00300", "00301"} - {prior["000000"]["instructor"]}).pop()
    plan = propose(client, base, "manual", scope, instructor=other)
    after = apply(client, base, plan)
    results = after[0]["results"]
    assert all(results[cid]["instructor"] != b["instructor"] for cid, b in prior.items())
    assert sum(bool(b["lock"]) for b in results.values()) == 1
    assert client.post(base + "/review", json=unsafe).status_code == 409
    assert apply(client, base, propose(client, base, "undo", {})) == before


def test_correction_invalidates_keep_and_export(client):
    from backend.tests.test_weekly_workspace import PROFILES

    pool = PROFILES.replace("00302", "00300")
    base, slots = preview(client, roster([1], existing=True), pool)
    generate(client, base, selection(slots, [0], "keep"))
    scope = {"0": ["000000"]}
    changed = apply(
        client, base, propose(client, base, "correct", scope, swimmer="01000000", field="age", value="1")
    )
    assert changed[0]["invalid"] and changed[0]["assigned_groups"] == 0
    (exported,) = csv.DictReader(io.StringIO(client.get(base + "/0.csv").text))
    assert not exported["instructor_id"] and "Outdated" in exported["review_state"]
    regenerated = apply(client, base, propose(client, base, "regenerate", scope))
    assert not regenerated[0]["results"]["000000"]["lock"]
    assert not regenerated[0]["results"]["000000"]["instructor"]


def test_correction_in_unprocessed_slot_waits_for_selection(client):
    bundle = json.loads(roster([1, 1]))
    bundle["files"][PAIRINGS_FILE] = bundle["files"][PAIRINGS_FILE].replace("01001000", "01000000")
    base, slots = preview(client, json.dumps(bundle))
    options = selection(slots, [0])
    generate(client, base, options)
    before = apply(client, base, propose(client, base, "correct", {"0": ["000000"]},
                                         swimmer="01000000", field="swimmer_type_id", value="1"))
    plan = propose(
        client,
        base,
        "correct",
        {"0": ["000000"], "1": ["001000"]},
        swimmer="01000000",
        field="swimmer_type_id",
        value="5",
        missing=True,
    )
    assert plan["eligible"] == 1
    staged = apply(client, base, plan)
    assert staged[0] == before[0] and not staged[1]["exported"]
    options = selection(slots, [1])
    after = generate(client, base, options)
    assert after[1]["assigned_groups"] == 1 and after[0] == before[0]


def test_release_preview_recovers_coverage_without_releasing_keep(client):
    from backend.jackrabbit_bundle import CLASSES_FILE, STUDENTS_FILE
    from backend.tests.test_weekly_workspace import PROFILES

    payload = json.loads(roster([2], existing=True))
    files = payload["files"]
    files[CLASSES_FILE] = files[CLASSES_FILE].replace(",00301,", ",,")
    header, first, second = csv.reader(io.StringIO(files[STUDENTS_FILE]))
    # Both v2 swimmers need adapted coverage. Only the second needs baby coverage.
    second[6] = "1"
    out = io.StringIO()
    csv.writer(out).writerows([header, first, second])
    files[STUDENTS_FILE] = out.getvalue()
    pool = (
        PROFILES.replace("00302", "00300").replace(",0,0,0,0,1\n", ",0,0,1,0,1\n")
        + PROFILES.splitlines()[1].replace("00302", "00301") + "\n"
    )
    base, slots = preview(client, json.dumps(payload), pool)
    before = generate(client, base, selection(slots, [0], "keep"))
    assert before[0]["assigned_groups"] == 1
    scope = {"0": ["000000", "000001"]}
    release = propose(client, base, "unlock", scope)
    assert release["slots"][0]["alternative"]["assigned_groups"] == 2
    assert apply(client, base, release, False) == before
    version = client.get("/api/weekly").json()["version"]
    locked = dict(version=version, action="manual", scope={"0": ["000001"]}, instructor="00300")
    assert client.post(base + "/review", json=locked).status_code == 400
    released = apply(client, base, propose(client, base, "unlock", scope))
    assert not released[0]["results"]["000000"]["lock"] and released[0]["assigned_groups"] == 1
    assert apply(client, base, propose(client, base, "regenerate", scope))[0]["assigned_groups"] == 2


def test_a_lost_protected_instructor_cannot_be_approved_by_lock(client):
    db.import_history_csv("swimmer_id,instructor_id,session,num_sessions,history_version,evidence,slot_start,role,class_id\n"
                          "01000000,00302,Spring,,1,actual,2026-06-29T16:00,regular,\n")
    base, slots = preview(client, roster([1]))
    generate(client, base, selection(slots, [0]))
    scope = {"0": ["000000"]}
    booking = client.get("/api/weekly").json()["slots"][0]["results"]["000000"]
    assert booking["origin"] == "continuity" and booking["instructor"] == "00302"
    changed = apply(client, base, propose(client, base, "manual", scope, instructor="00301"))
    assert changed[0]["results"]["000000"]["lock"]
    assert not propose(client, base, "finalize", scope)["eligible"]
    apply(client, base, propose(client, base, "acknowledge", scope, issue="continuity"))
    assert propose(client, base, "finalize", scope)["eligible"] == 1


def test_typed_history_without_dates_is_a_backup_and_never_a_dispute(client):
    base, slots = preview(client, roster([1]))
    generate(client, base, selection(slots, [0]))
    scope = {"0": ["000000"]}
    plan = propose(client, base, "correct", scope, swimmer="01000000", field="history", value="00302,Prior,6")
    apply(client, base, plan)
    booking = apply(client, base, propose(client, base, "regenerate", scope))[0]["results"]["000000"]
    assert (booking["origin"], booking["instructor"]) == ("continuity", "00302")
    assert booking["history"]["01000000"]["backup"]
    changed = apply(client, base, propose(client, base, "manual", scope, instructor="00301"))
    assert "continuity" not in {issue["code"] for issue in changed[0]["results"]["000000"]["issues"]}


def test_finalizing_one_slot_keeps_other_slot_undo_in_order(client):
    bundle = json.loads(roster([1, 1]))
    bundle["files"][PAIRINGS_FILE] = bundle["files"][PAIRINGS_FILE].replace("01001000", "01000000")
    base, slots = preview(client, json.dumps(bundle))
    before = generate(client, base, selection(slots, [0, 1]))
    scope = {str(i): list(s["results"]) for i, s in enumerate(before)}
    locked = apply(client, base, propose(client, base, "lock", {"1": scope["1"]}))
    corrected = apply(client, base, propose(
        client, base, "correct", scope, swimmer="01000000", field="age", value="9"
    ))
    apply(client, base, propose(client, base, "regenerate", scope))
    final = apply(client, base, propose(client, base, "finalize", {"0": scope["0"]}))
    assert final[0]["finalized"]
    for expected in (corrected, locked, before):
        restored = apply(client, base, propose(client, base, "undo", {}))
        assert restored == [final[0], expected[1]]


@pytest.mark.parametrize("terms", [("", "", ""), ("Fall", "Fall", "Spring")])
def test_shortage_draw_requires_separate_acknowledgement(tmp_path, monkeypatch, terms):
    from backend.tests.test_slot_quality import generate as run

    monkeypatch.setattr(server, "GENERATE_RATE_LIMIT_SECONDS", 0)
    bookings = [(f"00{i}", f"0{i},", term) for i, term in enumerate(terms, 1)]
    client, job, _, _ = run(tmp_path / "draw", bookings, "888", reverse=True)
    report = client.post("/api/weekly/from-run/" + job.name).json()
    base = "/api/weekly/" + report["id"]
    tie = report["slots"][0]["score_summary"]["shortage"]
    assert tie["affected"] == ["002", "003", "001"] and tie["open"] == ["001"]
    scope = {"0": tie["affected"]}

    def review(action, **options):
        response = client.post(base + "/review", json=dict(
            version=report["version"], action=action, scope=scope, **options
        ))
        assert response.status_code == 200
        return response.json()

    def confirm(action, **options):
        token = review(action, **options)["token"]
        return client.post(base + "/confirm", json=dict(token=token, apply=True)).json()

    if not any(terms):
        report = confirm("lock")
        report = confirm("regenerate")
        assert report["slots"][0]["score_summary"]["shortage"] == tie
    report = confirm("acknowledge", issue="unassigned")
    assert not review("finalize")["eligible"]
    report = confirm("acknowledge", issue="shortage_draw")
    if not any(terms):
        report = confirm("regenerate")
    assert review("finalize")["eligible"] == 3
    analysis = client.get(base + "/reports/analysis.csv", params=dict(version=report["version"]))
    rows = list(csv.DictReader(io.StringIO(analysis.text)))
    assert len(rows) == 3
    assert all("Acknowledged · Missing or conflicting registration term" in r["warnings"] for r in rows)
