"""Overlap, late completion, stop, retry and release for selected slots. The worker is held or failed on purpose."""

import csv
import io
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import api_contracts as wire, server
from backend.jackrabbit_bundle import CLASSES_FILE, PAIRINGS_FILE, STUDENTS_FILE
from backend.routers import weekly
from backend.tests.roster_support import _csv_text, _post_bundle, _test_services, complete_profile, make_bundle, ready_run
from backend.tests.test_renderer_contracts import check
from backend.tests.test_slot_selection import POOL, preview, roster, selection

MARKER = "Zzprivate"


@pytest.fixture
def services(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "GENERATE_RATE_LIMIT_SECONDS", 0)
    return _test_services(tmp_path)


@pytest.fixture
def client(services):
    return TestClient(server.create_app(services))


def starts():
    """Monday lessons at 16:00, 16:15, 16:30 and 17:00."""
    return roster([1, 1, 1, 1], stagger=True).replace(b"16:45,17:15", b"17:00,17:30")


def report(client):
    return check(wire.Workspace, client.get("/api/weekly"))


def choose(client, base, indices, default="reassign"):
    body = dict(selection(None, indices, default), version=report(client)["version"])
    return check(wire.Workspace, client.post(base + "/choices", json=body))


def run(client, base, revision):
    return client.post(base + "/run", json=dict(confirmed=True, revision=revision))


def finalize(client, base, index):
    now = report(client)
    body = dict(action="finalize", version=now["version"], scope={str(index): list(now["slots"][index]["results"])})
    plan = check(wire.Proposal, client.post(base + "/review", json=body))
    assert plan["eligible"], plan
    done = check(wire.Workspace, client.post(base + "/confirm", json=dict(token=plan["token"], apply=True)))
    assert done["slots"][index]["finalized"]


def refusal(response, text, status=409):
    assert response.status_code == status and text in response.json()["error"], response.text


def test_staggered_starts_never_overlap_selected_retained_or_finalized_work(client):
    base, slots = preview(client, starts())
    assert [(s["start"], s["overlaps"]) for s in slots] == [
        ("16:00", [1]), ("16:15", [0, 2]), ("16:30", [1]), ("17:00", [])]
    for pair in ([0, 1], [1, 2]):
        refusal(client.post(base + "/choices", json=selection(slots, pair)), "overlap", 400)
    # Touching lessons and the independent 17:00 slot can run together.
    assert run(client, base, choose(client, base, [0, 3])["revision"]).status_code == 200
    refusal(client.post(base + "/choices", json=selection(slots, [1])), "Slots 2 and 1 overlap", 400)
    finalize(client, base, 0)
    kept = report(client)["slots"][0]
    refusal(client.post(base + "/choices", json=selection(slots, [1])), "Slots 2 and 1 overlap", 400)
    refusal(client.post(base + "/choices", json=selection(slots, [0])), "review actions")
    assert run(client, base, choose(client, base, [2])["revision"]).status_code == 200
    done = report(client)["slots"]
    assert [s["exported"] for s in done] == [True, False, True, True] and done[0] == kept


def test_one_recurring_assignment_covers_every_listed_day(client):
    base, slots = preview(client, roster([2, 1]).replace(b",Mon,", b',\\"Mon, Wed\\",'))
    adjusted = client.post(base + "/adjust", json=dict(version=report(client)["version"], uniform=[
        cid for s in slots for cid, entry in s.get("schedules", {}).items() if entry["confirm_uniform"]]))
    now = check(wire.Workspace, adjusted)
    base = "/api/weekly/" + now["id"]
    first = next(s for s in now["slots"] if s["bookings"] == 2)
    assert first["weekdays"] == ["Monday", "Wednesday"]
    run(client, base, choose(client, base, [first["index"]])["revision"])
    done = report(client)["slots"][first["index"]]
    assert done["assigned_groups"] == 2 and len({b["instructor"] for b in done["results"].values()}) == 2


def test_stop_keeps_the_active_slot_and_refuses_every_competing_write(services, client, monkeypatch):
    bundle = roster([1, 1, 1, 1])
    base, _ = preview(client, bundle)
    run(client, base, choose(client, base, [0])["revision"])
    finalize(client, base, 0)
    before = report(client)["slots"][0]
    files = {p: p.read_bytes() for p in (services.paths.jobs_dir / base.split("/")[-1] / "slot_0").iterdir() if p.is_file()}
    entered, release, real = threading.Event(), threading.Event(), weekly.generate_slot

    def held(*args, **kwargs):
        entered.set()
        assert release.wait(30)
        return real(*args, **kwargs)

    monkeypatch.setattr(weekly, "generate_slot", held)
    revision = choose(client, base, [1, 2])["revision"]
    with ThreadPoolExecutor() as pool:
        running = pool.submit(run, client, base, revision)
        try:
            assert entered.wait(30)
            now = report(client)
            assert (now["phase"], now["active"], now["totals"]["selected"]) == ("running", 1, 2)
            upload = {"bundle": ("next.json", bundle), "profiles": ("pool.csv", POOL)}
            refusal(client.post("/api/weekly/preview", data=dict(mode="shared", choice="keep"), files=upload), "Wait")
            refusal(client.post(base + "/choices", json=selection(None, [3])), "Preview")
            refusal(client.post(base + "/choices", json=dict(slots={})), "Preview")
            refusal(client.post(base + "/adjust", json=dict(version=now["version"])), "Preview")
            refusal(run(client, base, revision), "Preview")
            body = dict(action="undo", version=now["version"], scope={})
            refusal(client.post(base + "/review", json=body), "Finish generating")
            assert client.post(base + "/pause").json()["phase"] == "stopping"
        finally:
            release.set()
        assert running.result(30).status_code == 200
    now = report(client)
    assert now["phase"] == "paused" and [s["status"] == "ready" for s in now["slots"]] == [False, False, True, False]
    assert now["slots"][1]["exported"] and now["slots"][0] == before
    assert all(path.read_bytes() == data for path, data in files.items())
    # The earlier confirmation cannot continue the rest.
    refusal(run(client, base, revision), "confirm the pool")
    # Leaving the rest unmatched returns the completed slots to review.
    left = check(wire.Workspace, client.post(base + "/choices", json=dict(slots={}, version=now["version"])))
    assert left["phase"] == "finished" and "revision" not in left and "totals" not in left
    assert left["slots"][2]["status"] == "unprocessed" and left["slots"][:2] == now["slots"][:2]
    finalize(client, base, 1)
    recovered = report(TestClient(server.create_app(services)))
    assert recovered["readonly"] and recovered["slots"][2]["status"] == "unprocessed"


def test_only_the_failed_slot_retries_after_a_fresh_confirmation(client, monkeypatch):
    base, _ = preview(client, roster([1, 1, 1]))
    real = weekly.generate_slot

    def fail(service, settings, root, slot, *args, **kwargs):
        if slot["index"] == 1:
            raise OSError(MARKER)
        return real(service, settings, root, slot, *args, **kwargs)

    monkeypatch.setattr(weekly, "generate_slot", fail)
    revision = choose(client, base, [0, 1])["revision"]
    run(client, base, revision)
    now = report(client)
    # Failed, not started and short-staffed are different states.
    assert [(s["status"], s["exported"]) for s in now["slots"]] == [
        ("complete", True), ("review", False), ("unprocessed", False)]
    assert MARKER not in json.dumps(now)
    finalize(client, base, 0)
    kept = report(client)["slots"][0]
    monkeypatch.setattr(weekly, "generate_slot", real)
    refusal(run(client, base, revision), "Preview")
    checked = choose(client, base, [1])
    # A checked retry can be left, and the slot is still shown as failed.
    left = check(wire.Workspace, client.post(base + "/choices", json=dict(slots={}, version=checked["version"])))
    assert left["phase"] == "finished" and left["slots"][1]["status"] == "review"
    run(client, base, choose(client, base, [1])["revision"])
    done = report(client)["slots"]
    assert done[1]["exported"] and done[0] == kept and done[2]["status"] == "unprocessed"


def test_withdrawn_profiles_refuse_a_confirmed_retry(services, client, monkeypatch):
    monkeypatch.setattr(services.repository, "export_instructors_solver_csv", lambda: POOL)
    base, _ = preview(client, roster([1, 1]), saved=True)
    run(client, base, choose(client, base, [0])["revision"])
    checked = choose(client, base, [1])
    monkeypatch.setattr(services.repository, "export_instructors_solver_csv",
                        lambda: "".join(POOL.splitlines(keepends=True)[:-1]))
    refusal(run(client, base, checked["revision"]), "Profiles or inputs changed")
    refusal(client.post(base + "/choices", json=selection(None, [1])), "Inputs changed")
    # Completed work can still be reached.
    left = check(wire.Workspace, client.post(base + "/choices", json=dict(slots={})))
    assert left["phase"] == "finished" and left["slots"][0]["exported"] and not left["slots"][1]["exported"]


def two_bookings(tmp_path, monkeypatch):
    """Two bookings in one slot, each with its own existing instructor."""
    services, client, files = ready_run(tmp_path, monkeypatch)
    tables = {name: list(csv.reader(io.StringIO(files[name]))) for name in (STUDENTS_FILE, CLASSES_FILE)}
    lesson = list(tables[CLASSES_FILE][1])
    lesson[0], lesson[2] = "00202", "00302"
    files[CLASSES_FILE] = _csv_text(CLASSES_FILE, [*tables[CLASSES_FILE][1:], lesson])
    files[PAIRINGS_FILE] = _csv_text(PAIRINGS_FILE, [
        ["00101", "00201", "", "One", "", "active"], ["00102", "00202", "", "Two", "", "active"]])
    imported = _post_bundle(client, make_bundle(files=files))
    assert imported.status_code == 200, imported.text
    return services, client


def test_separate_files_accept_one_choice_per_booking(tmp_path, monkeypatch):
    services, client = two_bookings(tmp_path, monkeypatch)
    ask = check(wire.ChoiceRequired, client.post("/api/generate", json={}), 409)
    assert [a["class_id"] for a in ask["existing_assignments"]] == ["00201", "00202"]
    body = dict(assignment_choice={"00201": "keep"}, assignment_fingerprint=ask["assignment_fingerprint"])
    # An incomplete answer is asked again and matches nothing.
    check(wire.ChoiceRequired, client.post("/api/generate", json=body), 409)
    body["assignment_choice"]["00202"] = "reassign"
    done = check(wire.Generation, client.post("/api/generate", json=body))
    kinds = {m["class_id"]: m["match_type"] for m in done["matches"]}
    assert kinds["00201"] == "pre-assigned" and kinds["00202"] != "pre-assigned"
    assert {m["class_id"]: m["instructor_id"] for m in done["matches"]}["00201"] == "00301"
    job = next(iter(done["result_files"].values())).split("/")[2]
    review = check(wire.Workspace, client.post("/api/weekly/from-run/" + job))
    assert review["choice"] is None
    assert {cid: b["lock"] for cid, b in review["slots"][0]["results"].items()} == {"00201": "Keep", "00202": ""}
    assert client.post("/api/generate", json=dict(assignment_choice={"00201": MARKER})).status_code == 400
    complete_profile(client, "00301", adapted=0)
    ask = check(wire.ChoiceRequired, client.post("/api/generate", json={}), 409)
    refused = client.post("/api/generate", json=dict(
        assignment_choice="keep", assignment_fingerprint=ask["assignment_fingerprint"]))
    refusal(refused, "Cannot keep instructor 00301 for swimmer 00101", 400)


def test_run_errors_never_repeat_file_contents(client, tmp_path, monkeypatch):
    base, _ = preview(client, roster([1], existing=True))
    attempts = {
        "slot": client.post(base + "/choices", json=dict(slots={MARKER: dict(default="keep", bookings={})})),
        "booking": client.post(base + "/choices", json=dict(slots={"0": dict(default="keep", bookings={MARKER: "keep"})})),
        "choice": client.post(base + "/choices", json=dict(slots={"0": dict(default=MARKER, bookings={})})),
        "revision": client.post(base + "/run", json=dict(confirmed=True, revision=MARKER)),
    }
    services, single = two_bookings(tmp_path / "single", monkeypatch)
    files = services.state.settings["last_selected_files"]
    original = dict(files)
    for purpose in ("classes", "swimmers", "instructors", "historical_pairings"):
        broken = tmp_path / f"{purpose}.csv"
        for name, text in {"columns": f"{MARKER},other\n1,{MARKER}\n", "quotes": f'class_id\n"{MARKER}\n',
                           "values": None}.items():
            if text is None:
                if not original[purpose]:
                    continue
                header, first, *rest = list(csv.reader(io.StringIO(Path(original[purpose]).read_text(encoding="utf-8"))))
                text = _rows([header, [first[0], *([MARKER] * (len(first) - 1))], *rest])
            broken.write_text(text, encoding="utf-8")
            files.update(original, **{purpose: str(broken)})
            attempts[f"{purpose} {name}"] = single.post("/api/generate", json=dict(assignment_choice="keep"))
    leaks = {name: reply.text for name, reply in attempts.items() if reply.status_code != 200 and MARKER in reply.text}
    assert not leaks
    assert sum(reply.status_code in (400, 409) for reply in attempts.values()) > 8, {
        name: (reply.status_code, reply.text[:200]) for name, reply in attempts.items()}


def _rows(rows):
    out = io.StringIO(newline="")
    csv.writer(out).writerows(rows)
    return out.getvalue()
