"""Reopen both report formats through the app routes with synthetic review state."""

import csv
import io
import json

import pytest
from fastapi.testclient import TestClient

from backend import db, server
from backend.jackrabbit_bundle import CLASSES_FILE, PAIRINGS_FILE, STUDENTS_FILE
from backend.tests.roster_support import _csv_text, _test_services
from backend.tests.test_review_actions import apply, propose
from backend.tests.test_slot_selection import generate, preview, roster, selection
from backend.tests.test_weekly_workspace import PROFILES
from data_generation.reconcile_fixed_roster import _pdf_cells


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "GENERATE_RATE_LIMIT_SECONDS", 0)
    return TestClient(server.create_app(_test_services(tmp_path)))


def mixed(client):
    bundle = json.loads(roster([4, 1, 1]))
    files = bundle["files"]
    classes = list(csv.reader(io.StringIO(files[CLASSES_FILE])))[1:]
    classes[-1][4] = "Tue"
    classes[-1][10] = "9/8/2026"
    del classes[3]
    files[CLASSES_FILE] = _csv_text(CLASSES_FILE, classes)
    links = list(csv.reader(io.StringIO(files[PAIRINGS_FILE])))[1:]
    links[3][1] = links[2][1]
    files[PAIRINGS_FILE] = _csv_text(PAIRINGS_FILE, links)
    header, *students = csv.reader(io.StringIO(files[STUDENTS_FILE]))
    for n, row in enumerate(students):
        row[1] = "" if n == 3 else f"Child{n}"
        row[9] = "RestrictedCanary"
        row[11] = "captured"
    output = io.StringIO()
    csv.writer(output).writerows([header, *students])
    files[STUDENTS_FILE] = output.getvalue()
    pool = (
        PROFILES + PROFILES.splitlines()[1].replace("00302,Robin", "00303,Alex") + "\n"
    )
    base, slots = preview(client, json.dumps(bundle), pool)
    options = selection(slots, [0, 1])
    generate(client, base, options)
    return base, client.get("/api/weekly").json()


def reopen(client, tmp_path, report, kind="assignment", **params):
    url = "/api/weekly/" + report["id"] + "/reports/" + kind
    params["version"] = report["version"]
    csv_file, pdf = [
        client.get(url + "." + ext, params=params) for ext in ("csv", "pdf")
    ]
    for response in (csv_file, pdf):
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        assert "attachment" in response.headers["content-disposition"]
    path = tmp_path / "test.pdf"
    path.write_bytes(pdf.content)
    text = " ".join(_pdf_cells(path))
    reader = csv.DictReader(io.StringIO(csv_file.text))
    records = list(reader)
    assert ("1 booking" if len(records) == 1 else f"{len(records)} bookings") in text
    assert ".0 " not in text.replace("· ID", "") and "(anonymous)" not in pdf.text
    for banned in (
        "RestrictedCanary",
        "medical",
        "confidence",
        "date_of_birth",
        "accommodation",
    ):
        assert banned.lower() not in (csv_file.text + text).lower()
    return records, text


def test_assignment_scope_and_audience(client, tmp_path):
    base, report = mixed(client)
    for layout in ("time", "instructor"):
        rows, text = reopen(client, tmp_path, report, layout=layout)
        assert len(rows) == 5
        assert {r["class_id"] for r in rows} == {
            "000000",
            "000001",
            "000002",
            "001000",
            "002000",
        }
        assert all(r["class_id"] in text for r in rows)
        pair = next(r for r in rows if r["class_id"] == "000002")
        assert pair["status"] == "Held" and pair["swimmer_2_id"] == "01000003"
        assert "01000002" in text and "01000003" in text and "Pending" in text
        if layout == "instructor":
            assert not rows[-1]["instructor_id"] and "Without an instructor" in text
        else:
            assert [r["start"] for r in rows[:4]] == ["16:00"] * 3 + ["16:30"]
        for i, iid in enumerate(report["pool"]):
            own, pdf = reopen(
                client,
                tmp_path,
                report,
                slots="0",
                layout=layout,
                audience="individual",
                instructor=i,
            )
            assert len(own) == 1
            expected = next(
                r for r in rows if r["instructor_id"] == iid and r["start"] == "16:00"
            )
            assert own[0]["swimmer_1_name"] == expected["swimmer_1_name"]
            assert own[0]["instructor_name"] in pdf and own[0]["swimmer_1_name"] in pdf
            assert not any(
                k.endswith("_id") or "score" in k or "lock" in k for k in own[0]
            )
            for other in rows:
                if other["class_id"] != expected["class_id"]:
                    assert other["swimmer_1_name"] not in pdf
            for value in (
                "Unassigned",
                "Without an instructor",
                "010000",
                "00000",
                *report["pool"],
            ):
                assert value not in pdf
    assert len(reopen(client, tmp_path, report, slots="0,1")[0]) == 4
    url = base + "/reports/assignment.csv"
    for args in (
        dict(audience="individual"),
        dict(instructor=0),
        dict(slots="9"),
        dict(audience="individual", instructor=-1),
    ):
        assert (
            client.get(url, params=dict(version=report["version"], **args)).status_code
            == 400
        )
    apply(client, base, propose(client, base, "finalize", {"1": ["001000"]}))
    assert client.get(url, params=dict(version=report["version"])).status_code == 409
    final = client.get("/api/weekly").json()
    rows, text = reopen(client, tmp_path, final, finalized=True)
    assert len(rows) == 1 and "Finalized" in text and "Draft" not in text


def test_mixed_reconciliation_and_empty_scope(client, tmp_path):
    base, report = mixed(client)
    reports = {}
    for kind in ("assignment", "analysis", "unassigned"):
        records, text = reopen(client, tmp_path, report, kind)
        reports[kind] = {row["class_id"]: row for row in records}
        assert all(row["class_id"] in text for row in records)
        assert "Pending" in text and "Held" in text
        if kind != "assignment":
            assert (
                "Missing required information" in text and "Not yet processed" in text
            )
            assert (
                client.get(
                    base + "/reports/" + kind + ".pdf",
                    params=dict(
                        version=report["version"], audience="individual", instructor=0
                    ),
                ).status_code
                == 400
            )
    assert reports["assignment"].keys() == reports["analysis"].keys()
    assert reports["unassigned"].keys() == {
        cid for cid, row in reports["analysis"].items() if not row["instructor_id"]
    }
    assert len(reports["unassigned"]) == 2
    assert all(r["next_step"] for r in reports["unassigned"].values())
    assert not reopen(client, tmp_path, report, "unassigned", slots="1")[0]


def test_pending_blocked_failed_and_unsupported(client, tmp_path, monkeypatch):
    from backend.routers import weekly

    bundle = json.loads(roster([1, 1, 1, 1]))
    files = bundle["files"]
    classes = list(csv.reader(io.StringIO(files[CLASSES_FILE])))[1:]
    classes[2][12] = "Other"
    classes[3][9] = ""
    files[CLASSES_FILE] = _csv_text(CLASSES_FILE, classes)
    base, slots = preview(client, json.dumps(bundle))

    def fail(*args, **kwargs):
        raise ValueError("RestrictedCanary")

    monkeypatch.setattr(weekly, "generate_slot", fail)
    generate(
        client,
        base,
        selection(slots, [next(s["index"] for s in slots if "profile_ids" in s)]),
    )
    report = client.get("/api/weekly").json()
    for kind in ("assignment", "analysis", "unassigned"):
        records, text = reopen(client, tmp_path, report, kind)
        assert {r["status"] for r in records} == {
            "Failed",
            "Blocked",
            "Pending",
            "Unsupported",
        }
        assert all(r["status"] in text and r["class_id"] in text for r in records)
        if kind != "assignment":
            assert all(r["next_step"] and not r["eligible"] for r in records)


def test_a_lost_protected_instructor_is_reported_as_a_dispute(client, tmp_path):
    db.import_history_csv("swimmer_id,instructor_id,session,num_sessions,history_version,evidence,slot_start,role,class_id\n"
                          "01000000,00302,Spring,,1,actual,2026-06-29T16:00,regular,\n")
    base, slots = preview(client, roster([1]))
    generate(client, base, selection(slots, [0]))
    _, text = reopen(client, tmp_path, client.get("/api/weekly").json(), "analysis")
    assert "Preserved" in text and "Backup" not in text
    apply(client, base, propose(client, base, "manual", {"0": ["000000"]}, instructor="00301"))
    (changed,), text = reopen(client, tmp_path, client.get("/api/weekly").json(), "analysis")
    assert "Displaced" in text and "Continuity dispute" in changed["warnings"]


def test_confirmed_corrections_and_continuity(client, tmp_path):
    base, slots = preview(client, roster([1]))
    generate(client, base, selection(slots, [0]))

    def report(kind="analysis"):
        records, text = reopen(client, tmp_path, client.get("/api/weekly").json(), kind)
        return records[0], text

    scope = {"0": ["000000"]}
    apply(
        client,
        base,
        propose(
            client,
            base,
            "correct",
            scope,
            swimmer="01000000",
            field="history",
            value="00302,Prior,6",
        ),
    )
    stale, text = report()
    assert (
        "Outdated" in text
        and not stale["compatibility"]
        and "regenerate" in stale["next_step"]
    )
    apply(client, base, propose(client, base, "regenerate", scope))
    original, text = report()
    assert "Backup used" in text and "6 reported lessons" in original["continuity"]
    plan = propose(client, base, "manual", scope, instructor="00301")
    assert report()[0] == original
    apply(client, base, plan)
    changed, text = report()
    assert changed["instructor_id"] == "00301" and "Manual choice" in text
    assert "Backup not used" in text and "Continuity dispute" not in changed["warnings"]
    apply(client, base, propose(client, base, "undo", {}))
    assert report()[0] == original
    apply(
        client,
        base,
        propose(
            client, base, "correct", scope, swimmer="01000000", field="age", value="1"
        ),
    )
    for kind in ("assignment", "analysis", "unassigned"):
        held, text = report(kind)
        assert held["status"] == "Held" and not held["instructor_id"]
        assert held["swimmer_1_age"] == "1" and "Age 1" in text


def test_occupied_and_protected(client, tmp_path):
    base, slots = preview(client, roster([3]), PROFILES)
    done = generate(client, base, selection(slots, [0]))
    assigned = next(cid for cid, b in done[0]["results"].items() if b["instructor"])
    apply(client, base, propose(client, base, "lock", {"0": [assigned]}))
    report = client.get("/api/weekly").json()
    rows, pdf = reopen(client, tmp_path, report, "unassigned")
    assert len(rows) == 2 and "Protected assignments" in pdf
    assert all(
        (row["eligible"], row["free"], row["locked_bookings"]) == ("1", "0", assigned)
        for row in rows
    )
    assert all("Review locks" in row["next_step"] for row in rows)


@pytest.mark.parametrize(
    "types,traits,decision",
    [("17", "1,2,1,3", "Fairness"), ("35", "1,2,4,1", "Familiarity")],
)
def test_decision_evidence(tmp_path, types, traits, decision):
    from backend.tests.test_slot_quality import generate as run

    client, job, payload, _ = run(
        tmp_path / "single",
        [("001", "01,", "Fall"), ("002", "02,", "Fall")],
        types,
        traits=traits,
        history="cover" if decision == "Familiarity" else None,
    )
    report = client.post("/api/weekly/from-run/" + job.name).json()
    records, pdf = reopen(client, tmp_path, report, "analysis")
    assert decision in pdf and decision in records[0]["decisions"]
    for row in records:
        match = next(m for m in payload["matches"] if m["class_id"] == row["class_id"])
        assert (
            row["compatibility"]
            == row["swimmer_1_score"]
            == f"{match['compatibility_score']:.1f}%"
        )
        assert row["compatibility"] in pdf


@pytest.mark.parametrize("types", ["18", "17", "88"])
def test_pair_measures_and_concurrent_warnings(tmp_path, types):
    from backend.tests.test_slot_quality import generate as run

    client, job, payload, _ = run(
        tmp_path / "single", [("001", "01,02", "Fall")], types
    )
    report = client.post("/api/weekly/from-run/" + job.name).json()
    (row,), pdf = reopen(client, tmp_path, report, "analysis")
    match = payload["matches"][0]
    for key in ("swimmer_1_score", "swimmer_2_score", "compatibility"):
        value = match["compatibility_score" if key == "compatibility" else key]
        assert row[key] == ("Unassessed" if value is None else f"{value:.1f}%")
        assert row[key] in pdf
    for member in match["member_review"]:
        if member["action"]:
            assert member["swimmer_id"] in row["warnings"] and member["label"] in pdf


def test_finalized_shortage_and_partial_scope(client, tmp_path):
    base, slots = preview(client, roster([2, 1]), PROFILES)
    first, second = generate(client, base, selection(slots, [0, 1]))
    scope = {"0": list(first["results"])}
    apply(client, base, propose(client, base, "acknowledge", scope, issue="all"))
    apply(client, base, propose(client, base, "finalize", scope))
    report = client.get("/api/weekly").json()
    for kind in ("assignment", "analysis", "unassigned"):
        rows, pdf = reopen(client, tmp_path, report, kind, finalized=True)
        assert len(rows) == (1 if kind == "unassigned" else 2)
        assert all(
            "Finalized" in r["review_state"] and "Incomplete" in r["review_state"]
            for r in rows
        )
        assert "Finalized" in pdf and "Incomplete" in pdf and "Draft" not in pdf
        assert second["start"] not in pdf


def test_no_qualifications_and_private_details(client, tmp_path):
    bundle = json.loads(roster([1]))
    files = bundle["files"]
    header, student = csv.reader(io.StringIO(files[STUDENTS_FILE]))
    student[10] = "RestrictedCanary"
    student[12] = "captured"
    text = io.StringIO()
    csv.writer(text).writerows([header, student])
    files[STUDENTS_FILE] = text.getvalue()
    base, slots = preview(client, json.dumps(bundle), PROFILES.rstrip()[:-1] + "0\n")
    generate(client, base, selection(slots, [0]))
    report = client.get("/api/weekly").json()
    for kind in ("assignment", "analysis", "unassigned"):
        (row,), pdf = reopen(client, tmp_path, report, kind)
        assert "adapted" not in (str(row) + pdf).lower()
        if kind != "assignment":
            assert row["eligible"] == row["free"] == "0"
            assert "No qualified instructor" in pdf and row["next_step"]


def test_measured_zero_and_safe_cells(tmp_path):
    from backend.services import review_reports
    from backend.services.report_evidence import analysis

    row = dict(
        instructor_id="001",
        swimmer_1_id="002",
        swimmer_2_id="003",
        swimmer_1_name="=SUM(2)",
        swimmer_2_name="A & B",
    )
    entry = dict(
        instructor="001",
        history={},
        score=0,
        fit="Priority review",
        members=[
            dict(swimmer_id="002", score=0, label="Priority review"),
            dict(swimmer_id="003", score=None, label="Insufficient information"),
        ],
        issues=[
            dict(code="fit/002", acknowledged=False, level="required"),
            dict(code="fit/003", acknowledged=False, level="suggested"),
        ],
    )
    analysis(row, {}, entry)
    assert row["swimmer_1_score"] == row["compatibility"] == "0.0%"
    assert row["swimmer_2_score"] == "Unassessed"
    assert (
        "Priority review" in row["warnings"]
        and "Insufficient information" in row["warnings"]
    )
    assert "'=SUM(2)" in review_reports.csv_bytes(tuple(row), [row]).decode()


def test_selected_booking_never_expands(client, tmp_path):
    base, report = mixed(client)
    scope = {"0": ["000002"]}
    preview = propose(client, base, "export", scope)
    params = dict(version=report["version"], selection=preview["token"])
    url = base + "/reports/analysis.csv"
    assert client.get(url, params=params).status_code == 409
    apply(client, base, preview)
    for kind in ("assignment", "analysis", "unassigned"):
        (row,), pdf = reopen(client, tmp_path, report, kind, selection=preview["token"])
        assert (
            row["class_id"] == "000002" and "01000003" in pdf and "01000001" not in pdf
        )
    rows, text = reopen(
        client,
        tmp_path,
        report,
        selection=preview["token"],
        audience="individual",
        instructor=0,
    )
    assert not rows and "Held" not in text
    apply(client, base, propose(client, base, "export", {"0": ["000001"]}))
    assert client.get(url, params=params).status_code == 409


def test_recovered_finalized_reports_verify_staged_profiles(client, tmp_path):
    base, slots = preview(client, roster([1, 1]))
    done = generate(client, base, selection(slots, [0]))
    apply(client, base, propose(client, base, "finalize", {"0": list(done[0]["results"])}))
    report = client.get("/api/weekly").json()

    def restart():
        fresh = TestClient(server.create_app(_test_services(tmp_path)))
        return fresh

    reopened = restart()
    assert reopened.get("/api/weekly").json()["readonly"]
    reopen(reopened, tmp_path, report, finalized=True)
    root = tmp_path / "jobs" / report["id"]
    path = root / "slot_0" / "confirmed.csv"
    with path.open(encoding="utf-8-sig", newline="") as stream:
        header, student = csv.reader(stream)
    student[header.index("age")] = "1"  # Nobody in the synthetic pool can teach babies.
    with path.open("w", encoding="utf-8", newline="") as stream:
        csv.writer(stream).writerows([header, student])
    for app in (client, reopened):
        assert app.get(base + "/summary.csv").status_code == 409
        assert app.get(base + "/finalized.csv").status_code == 409
        for ext in ("csv", "pdf"):
            response = app.get(base + "/reports/assignment." + ext,
                               params=dict(version=report["version"], finalized=True))
            assert response.status_code == 409
    assert client.post(base + "/choices", json=selection(slots, [1])).status_code == 409
    changed = restart()
    assert changed.get("/api/weekly").json() == {}
    assert changed.get(base + "/finalized.csv").status_code == 404
