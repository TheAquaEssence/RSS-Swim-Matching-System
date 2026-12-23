"""Synthetic exporter files through the whole desktop workflow, with every booking accounted for.

These fixtures cannot show live source completeness, attendance or packaged Windows behaviour.
"""

import csv
import io
import json
from collections import Counter
from pathlib import Path

import pytest

from backend import db
from backend.jackrabbit_bundle import CLASSES_FILE, PAIRINGS_FILE, STUDENTS_FILE, parse_jackrabbit_bundle
from backend.tests.test_booking_scope import client, edit, exported, report, v3  # noqa: F401
from backend.tests.test_eligibility_review import ALL, people, pool
from backend.tests.test_history_runs import HEADER
from backend.tests.test_slot_selection import generate
from data_generation.reconcile_fixed_roster import _pdf_cells

FIXTURES = Path(__file__).parent / "fixtures"
LEGACY = (FIXTURES / "synthetic_handoff_v2.json").read_text(encoding="utf-8")


def version_1():
    """The oldest supported file has no capture status, so its blanks prove nothing."""
    data = json.loads(LEGACY)
    data["format_version"] = 1
    rows = list(csv.DictReader(io.StringIO(data["files"][STUDENTS_FILE])))
    out = io.StringIO()
    writer = csv.DictWriter(out, [h for h in rows[0] if not h.endswith("Capture Status")], extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    data["files"][STUDENTS_FILE] = out.getvalue()
    return json.dumps(data)


def retried(bundle, recovered, unresolved):
    """Attach one grouped retry pass that recovered some reads and left the listed ones."""
    data = json.loads(bundle)
    files = {}
    for name in {file for file, *_ in unresolved} | {STUDENTS_FILE}:
        failed = [item for item in unresolved if item[0] == name]
        extra = recovered if name == STUDENTS_FILE else 0
        total = len(failed) + extra
        files[name] = dict(records=len({i[2] for i in failed}) + extra, eligible=total, attempted=total,
                           recovered=extra, unresolved=len(failed))
    totals = {k: sum(f[k] for f in files.values()) for k in ("eligible", "attempted", "recovered", "unresolved")}
    data["evidence"]["retry"] = dict(
        kind="bundle", outcome="complete", started_at="2026-12-22T00:00:00.000Z", files=files, records_without_id=0,
        totals=dict(totals, records=len({i[1:3] for i in unresolved}) + recovered),
        unresolved=[dict(file=f, record_type=t, record_id=i, field=field, category="http") for f, t, i, field in unresolved])
    return json.dumps(data)


def handoff():
    """Two slots, several weekdays, a pair, failed reads, an empty class and links outside the export."""
    bundle = v3([
        dict(members=["000102", "000103"], size=2), dict(members=["000104"]), dict(members=["000105"]),
        dict(members=["000106"], roster="failed"), dict(members=[], size=0),
        dict(members=["000107"], days=["Tuesday", "Thursday"], same=True),
    ])
    bundle = people(bundle, s104=dict(capture="failed"))
    bundle = edit(bundle, PAIRINGS_FILE, lambda rows: rows.extend([
        ["000102", "09999", "", "Other", "Term A", "active"], ["000107", "09998", "00301", "", "Winter", "archived"]]))
    return retried(bundle, 2, [(STUDENTS_FILE, "student", "000104", "Skill Level"),
                               (PAIRINGS_FILE, "class", "000204", "Enrollment")])


def run(client, bundle, staff, levels=None, **fields):  # noqa: F811
    files = {"bundle": ("export.json", bundle), "profiles": ("pool.csv", staff)}
    if history := fields.pop("history", None):
        files["history"] = ("history.csv", history)
    response = client.post("/api/weekly/preview", files=files,
                           data={"mode": "shared", "choice": fields.pop("choice", "reassign"), **fields})
    assert response.status_code == 200, response.text
    current = response.json()
    options = {"slots": {str(s["index"]): dict(default=current["choice"], bookings={}, levels=levels or {})
                         for s in current["slots"] if s["status"] == "unprocessed"}}
    return generate(client, "/api/weekly/" + current["id"], options)


def outcome(slots):
    return {cid: (b["instructor"], b["origin"], b["reason"], sorted(i["code"] for i in b["issues"]))
            for s in slots for cid, b in s["results"].items()}


def check_reports(client, tmp_path):  # noqa: F811
    """The CSV, the PDF and the screen list the same bookings with the same instructor."""
    rows = exported(client)
    path = tmp_path / "assignment.pdf"
    path.write_bytes(exported(client, fmt="pdf"))
    text = " ".join(_pdf_cells(path))
    shown = {cid: b["instructor"] for s in report(client)["slots"] for cid, b in s.get("results", {}).items()}
    assert {r["class_id"]: r["instructor_id"] for r in rows} == shown and len(rows) == len(shown)
    assert all(cid in text for cid in shown)
    return rows


def test_every_exported_class_is_accounted_for(client, tmp_path):  # noqa: F811
    bundle = handoff()
    source = {r["Class ID"] for r in csv.DictReader(io.StringIO(json.loads(bundle)["files"][CLASSES_FILE]))}
    slots = run(client, bundle, pool(ALL, ALL))
    rows = check_reports(client, tmp_path)
    counts = {i["code"]: i["count"] for i in report(client)["import_summary"]}
    states = Counter(r["status"] for r in rows)
    assert states == {"Assigned": 3, "Held": 1, "Unassigned": 1}
    assert len(source) == sum(states.values()) + counts["empty_zero"] == 6
    assert counts["other_classes"] == 1 and counts["archived"] == 1
    held = next(r for r in rows if r["class_id"] == "000204")
    assert held["status"] == "Held" and not held["instructor_id"]
    pair = next(r for r in rows if r["class_id"] == "000201")
    assert (pair["swimmer_1_id"], pair["swimmer_2_id"]) == ("000102", "000103")
    # One recurring booking stays one row covering both days.
    assert next(r for r in rows if r["class_id"] == "000206")["weekday"] == "Tuesday, Thursday"
    visits = sum(s["enrolled"] for s in slots)
    assert visits == 6 and sum(s["held"] + s["shortage"] + s["other_unassigned"] + s["assigned_groups"] for s in slots) == 5
    # The retry pass is reported once, with its open reads linked to bookings.
    base = "/api/weekly/" + report(client)["id"]
    items = [i for g in client.get(base + "/import-summary").json()["groups"] for i in g["items"]]
    assert next(i for i in items if i["code"] == "retry_recovered")["count"] == 2
    failed = {i["title"]: [cid for _, cid in i["bookings"]] for i in items if i["code"] == "retry_unresolved"}
    assert failed == {"Enrollment could not be read": ["000204"], "Skill Level could not be read": ["000202"]}


@pytest.mark.parametrize("bundle", [version_1(), LEGACY], ids=["v1", "v2"])
def test_legacy_exports_use_the_same_rules(client, tmp_path, bundle):  # noqa: F811
    parsed = parse_jackrabbit_bundle(bundle.encode())
    assert parsed.staging is None and len(parsed.files) == 4
    # A legacy level carries no completion evidence, so staff confirm it before the pair is matched.
    slot, = run(client, bundle, pool((), ALL))
    assert not slot["results"]["00201"]["instructor"]
    assert "current RSS unconfirmed" in slot["results"]["00201"]["reason"]
    levels = {sid: [dict(status="current", level=4)] for sid in ("00101", "00102")}
    slot, = run(client, bundle, pool((), ALL), levels)
    # Neither version can rule out an adapted requirement, so only qualified staff are used.
    assert slot["results"]["00201"]["instructor"] == "00301"
    row, = check_reports(client, tmp_path)
    assert (row["swimmer_1_id"], row["swimmer_2_id"], row["status"]) == ("00101", "00102", "Assigned")
    again, = run(client, bundle, pool((), ALL), levels)
    assert outcome([again]) == outcome([slot])


def test_repeated_runs_and_history_sources_agree(client):  # noqa: F811
    text = HEADER + "000102,00301,Winter,4\n000103,00301,Winter,4\n000105,00300,Winter,2\n"
    bundle, staff = handoff(), pool(ALL, ALL, ALL)
    by_file = outcome(run(client, bundle, staff, history=text))
    assert not db.list_sessions()
    db.import_history_csv(text)
    stored = db.load_historical_pairings_csv()
    by_database = outcome(run(client, bundle, staff))
    assert by_file == by_database == outcome(run(client, bundle, staff))
    assert by_file["000201"][:2] == ("00301", "continuity")
    # No run writes to history, and leaving it out changes the reason as well as the source.
    assert db.load_historical_pairings_csv() == stored
    assert outcome(run(client, bundle, staff, history_source="none"))["000201"][1] != "continuity"


def test_row_order_never_changes_the_result(client):  # noqa: F811
    def backwards(bundle):
        for name in (CLASSES_FILE, PAIRINGS_FILE):
            bundle = edit(bundle, name, lambda rows: rows.__setitem__(slice(1, None), rows[:0:-1]))
        data = json.loads(bundle)
        for key in ("classes", "students"):
            data["evidence"][key].reverse()
        return json.dumps(data)

    def decided(bundle):
        # The reason text names partners in file order, so compare the decision itself.
        return {cid: (who, origin, codes) for cid, (who, origin, _, codes) in outcome(run(client, bundle, staff)).items()}

    staff = pool(ALL, ALL)
    assert decided(handoff()) == decided(backwards(handoff()))


def test_import_leaves_the_exporter_file_and_saved_profiles_alone(client, tmp_path):  # noqa: F811
    path = tmp_path / "export.json"
    path.write_text(handoff(), encoding="utf-8")
    before = path.read_bytes()
    run(client, path.read_text(encoding="utf-8"), pool(ALL, ALL))
    assert path.read_bytes() == before and not db.list_instructors() and not db.list_sessions()


def test_post_run_comparison_uses_withheld_references_and_both_partners(client, tmp_path):  # noqa: F811
    from data_generation.compare_reassign import compare_reassign

    bundle = people(v3([dict(members=["000101", "000102"], size=2), dict(members=["000103"])]),
                    s102=dict(disabilities="captured"))
    slot, = run(client, bundle, pool((), ALL, ALL), history=HEADER + "000101,00301,Fall,3\n")
    job, = [f.parent for f in tmp_path.rglob("classes_eligible.csv")]
    before = (job / "result.json").read_bytes()
    assert slot["results"]["000201"]["instructor"] == "00301"
    pair = ["000102", "000101"]
    counts = compare_reassign(job, {"000201": (pair, "00300"), "000202": (["000101"], "00301")})
    assert counts["different"] == counts["requires_adapted"] == counts["chosen_familiar"] == 1
    assert counts["excluded_missing_or_changed"] == 1
    assert compare_reassign(job, {"000201": (pair, "00301")}) == {"same": 1}
    assert compare_reassign(job, {"000201": (pair, "00302")})["unscored"] == 1
    assert compare_reassign(job, {"000201": (pair, "00999")})["outside_pool"] == 1
    assert (job / "result.json").read_bytes() == before


def test_measured_tie_and_reassign_independence(client, tmp_path):  # noqa: F811
    from backend.tests.test_assessments import sheet, upload
    from backend.tests.test_slot_selection import preview
    from data_generation.compare_reassign import compare_reassign

    empty = v3([{}, {}])
    staff = pool(ALL, ALL)
    preview(client, empty, staff)
    assert upload(client, sheet("000101,,,,1,2026-01-01", "000102,,,,1,2026-01-01"), apply=True)["applied"]
    first, = run(client, empty, staff)
    job, = [f.parent for f in tmp_path.rglob("classes_eligible.csv")]
    reference = first["results"]["000202"]["instructor"]
    assert compare_reassign(job, {"000201": (["000101"], reference)}) == {
        "different": 1, "equal_score": 1, "reference_occupied": 1, "no_counted_history": 1, "equivalent_swap": 1,
    }

    def assign(rows):
        rows[1][2] = reference

    changed = json.loads(edit(empty, CLASSES_FILE, assign))
    item = changed["evidence"]["classes"][0]
    item["instructors"].update(status="captured", ids=[reference])
    item["exported_instructor_ids"] = [reference]
    second, = run(client, json.dumps(changed), staff)
    assert second["existing"] and not first["existing"]
    assert {k: b["instructor"] for k, b in first["results"].items()} == {
        k: b["instructor"] for k, b in second["results"].items()
    }
