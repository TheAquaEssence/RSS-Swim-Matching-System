"""Reconcile the on-screen report, the CSV and the PDF, and finalize slots independently. Synthetic data only."""

import base64
import csv
import io
import re
import zlib

import pytest
from pypdf import PdfReader

from backend import review_contracts as reviewed
from backend.services import review_reports
from backend.tests.test_renderer_contracts import check
from backend.tests.test_review_actions import apply, client, propose  # noqa: F401
from backend.tests.test_review_reports import mixed
from backend.tests.test_slot_selection import generate, preview, roster, selection
from backend.tests.test_weekly_workspace import PROFILES


def test_mixed_script_name_survives_csv_and_pdf():
    row = dict.fromkeys(review_reports.SCHEDULE, "")
    row.update(swimmer_1_name="Zoë 李", instructor_name="李 & Zoë", review_state="Draft")
    csv_data = review_reports.csv_bytes(review_reports.SCHEDULE, [row])
    assert next(csv.DictReader(io.StringIO(csv_data.decode("utf-8")))) == row
    pdf = review_reports.pdf_bytes("assignment", [row], grouped=True)
    text = PdfReader(io.BytesIO(pdf)).pages[0].extract_text()
    assert "Zoë 李" in text and "李 & Zoë" in text


def pages(content):
    """Printed text of each page, in order."""
    found = []
    for stream in re.findall(rb"\bstream\r?\n(.*?)endstream", content, re.S):
        page = zlib.decompress(base64.a85decode(stream, adobe=True))
        found.append([
            re.sub(r"\\(\d{3})", lambda m: chr(int(m[1], 8)), re.sub(r"\\([()\\])", r"\1", item.decode("latin1")))
            for item in re.findall(rb"\(((?:[^()\\]|\\.)*)\) Tj", page)
        ])
    return found


def deliver(client, report, kind="assignment", **params):  # noqa: F811
    """Read the preview and both files for one request, and require the same rows."""
    base = "/api/weekly/" + report["id"]
    params["version"] = report["version"]
    shown = check(reviewed.ReportPreview, client.get(f"{base}/report-preview/{kind}", params=params))
    text, pdf = (client.get(f"{base}/reports/{kind}.{ext}", params=params) for ext in ("csv", "pdf"))
    assert text.status_code == pdf.status_code == 200
    assert not text.content.startswith(b"\xef\xbb\xbf") and b"\r\n" in text.content
    reader = csv.DictReader(io.StringIO(text.text, newline=""))
    rows = list(reader)
    assert reader.fieldnames == shown["fields"]
    assert rows == [row["values"] for row in shown["rows"]]
    printed = [" ".join(page) for page in pages(pdf.content)]
    whole = " ".join(printed)
    for section in {row["section"] for row in shown["rows"]}:
        assert section in whole
    for row in rows:
        for key in ("class_id", "swimmer_1_id", "swimmer_2_id", "swimmer_1_name", "instructor_name"):
            assert (row.get(key) or "") in whole
    counts = shown["counts"]
    assert counts["bookings"] == len(rows) == sum(counts[k] for k in ("assigned", "unassigned", "held", "unmatched"))
    return shown, rows, printed


def bookings(slots):
    return {cid for slot in slots for cid in slot.get("membership", slot.get("blocked_members", {}))}


def test_every_scope_reconciles_with_the_workspace(client):  # noqa: F811
    _, report = mixed(client)
    slots = report["slots"]
    # One slot, one day, the full import, and each layout list the same bookings as the workspace.
    monday = [s for s in slots if s["weekday"] == "Monday"]
    assert 1 < len(monday) < len(slots)
    for chosen in ([slots[0]], monday, slots):
        want = bookings(chosen)
        scope = "all" if chosen is slots else ",".join(str(s["index"]) for s in chosen)
        by_time = None
        for layout in ("time", "instructor"):
            shown, rows, _ = deliver(client, report, slots=scope, layout=layout)
            assert {r["class_id"] for r in rows} == want and len(rows) == len(want)
            assert shown["slots"] == [s["index"] for s in chosen] and shown["outcome"] == "draft"
            assert shown["counts"]["assigned"] == sum(s["assigned_groups"] for s in chosen)
            key = sorted(tuple(r.items()) for r in rows)
            assert by_time in (None, key)
            by_time = key
        analysis = deliver(client, report, "analysis", slots=scope)[1]
        assert {r["class_id"] for r in analysis} == want
        shown, rows, _ = deliver(client, report, "unassigned", slots=scope)
        assert {r["class_id"] for r in rows} == {r["class_id"] for r in analysis if not r["instructor_id"]}
        assert not shown["counts"]["assigned"]


@pytest.mark.parametrize("student, expected", [
    ({"dob": "2018-01-01"}, "8"),
    ({"dob": "2024-03-05"}, "2.4"),
    ({"dob": "2024-02-24"}, "2.5"),
    ({"dob": "2024-08-24"}, "2"),
    # Matching and Review use the birth date, also when an earlier age is still recorded.
    ({"dob": "2018-01-01", "age": "3"}, "8"),
    ({"age": "7.5"}, "7.5"),
    ({"dob": "not a date"}, ""),
    ({}, ""),
])
def test_ages_come_from_the_evidence_that_review_uses(student, expected):
    booking = {"day_of_week": "Monday", "start_date": "2026-08-24", "end_date": "2026-12-04"}
    assert review_reports.shown_age(student, booking) == expected


def test_individual_schedule_omits_everyone_and_everything_else(client):  # noqa: F811
    base, report = mixed(client)
    management = deliver(client, report)[1]
    taught = [r for r in management if r["instructor_id"] == report["pool"][0]]
    shown, own, printed = deliver(client, report, audience="individual", instructor=0)
    assert len(own) == len(taught) > 0
    assert not any(key.endswith("_id") or key.endswith("_ids") or key == "lock_origin" for key in shown["fields"])
    text = " ".join(printed) + str(own)
    # The slot also has a held pair. The schedule does not mention that anything is open.
    for word in ("Incomplete", "Held", "Unassigned", "Pending", *report["pool"], "0100"):
        assert word not in text
    assert "Draft" in text and "for " + own[0]["instructor_name"] in printed[0]
    others = {r["swimmer_1_name"] for r in management if r["instructor_id"] != report["pool"][0] and r["swimmer_1_name"]}
    assert others and not any(name in text for name in others - {r["swimmer_1_name"] for r in own})
    # A correction makes the first booking ineligible. The instructor's copy drops it, management keeps it as held.
    cid = taught[0]["class_id"]
    index = next(s["index"] for s in report["slots"] if cid in s.get("results", {}))
    apply(client, base, propose(client, base, "correct", {str(index): [cid]}, swimmer=taught[0]["swimmer_1_id"], field="age", value="1"))
    after = client.get("/api/weekly").json()
    held = next(r for r in deliver(client, after)[1] if r["class_id"] == cid)
    assert (held["status"], held["instructor_id"], held["instructor_name"]) == ("Held", "", "")
    assert len(deliver(client, after, audience="individual", instructor=0)[1]) == len(own) - 1


def test_three_of_five_slots_finalize_and_keep_their_files(client):  # noqa: F811
    # One instructor. Slots 1 and 3 have a second booking that nobody is free for.
    base, slots = preview(client, roster([1, 2, 1, 2, 1]), PROFILES)
    before = generate(client, base, selection(slots, range(5)))
    scope = {str(s["index"]): list(s["results"]) for s in before}
    plan = propose(client, base, "finalize", scope)
    assert [s["index"] for s in plan["slots"]] == [0, 2, 4] and plan["eligible"] == 3
    assert [(e["slot"], e["reason"]) for e in plan["excluded"]] == [(i, "Acknowledge required concerns") for i in (1, 3)]
    # Cancelling changes nothing, and a cancelled preview is used up.
    assert apply(client, base, plan, False) == before
    assert client.post(base + "/confirm", json=dict(token=plan["token"], apply=True)).status_code == 409
    # Locking never acknowledges. Neither one finalizes.
    first = {"1": scope["1"]}
    locked = apply(client, base, propose(client, base, "lock", first))
    assert [b["issues"] for b in locked[1]["results"].values()] == [b["issues"] for b in before[1]["results"].values()]
    # A plan made before a later change is refused.
    early = propose(client, base, "finalize", scope)
    told = apply(client, base, propose(client, base, "acknowledge", first, issue="unassigned"))
    assert [b["lock"] for b in told[1]["results"].values()] == [b["lock"] for b in locked[1]["results"].values()]
    assert not any(s["finalized"] for s in told)
    late = client.post(base + "/confirm", json=dict(token=early["token"], apply=True))
    assert late.status_code == 409 and client.get("/api/weekly").json()["slots"] == told
    apply(client, base, propose(client, base, "undo", {}))
    final = apply(client, base, propose(client, base, "finalize", scope))
    assert [s["finalized"] for s in final] == [True, False, True, False, True]
    report = client.get("/api/weekly").json()
    shown, rows, printed = deliver(client, report, finalized=True)
    assert shown["slots"] == [0, 2, 4] and shown["outcome"] == "finalized" and len(rows) == 3
    assert "Draft" not in " ".join(printed)
    assert deliver(client, report)[0]["outcome"] == "draft"
    # Nothing can change a finalized slot, and its rows stay the same while others move on.
    for action, options in {
        "regenerate": {}, "lock": {}, "unlock": {}, "accept": {}, "finalize": {}, "acknowledge": dict(issue="all"),
        "correct": dict(swimmer="01000000", field="age", value="1"),
    }.items():
        refused = propose(client, base, action, {"0": scope["0"]}, **options)
        assert not refused["eligible"] and refused["excluded"][0]["reason"] == "Finalized", action
        assert client.post(base + "/confirm", json=dict(token=refused["token"], apply=True)).status_code == 400
    apply(client, base, propose(client, base, "acknowledge", first, issue="unassigned"))
    apply(client, base, propose(client, base, "finalize", first))
    report = client.get("/api/weekly").json()
    again, later, _ = deliver(client, report, finalized=True)
    assert again["outcome"] == "incomplete" and [r for r in later if r["start"] != before[1]["start"]] == rows


def test_changed_input_stops_a_previewed_finalize(client, tmp_path):  # noqa: F811
    base, slots = preview(client, roster([1, 1]))
    before = generate(client, base, selection(slots, [0, 1]))
    plan = propose(client, base, "finalize", {str(i): list(s["results"]) for i, s in enumerate(before)})
    report = client.get("/api/weekly").json()
    path = tmp_path / "jobs" / report["id"] / "slot_1" / "confirmed.csv"
    path.write_text(path.read_text(encoding="utf-8").replace("Active", "Changed") + "\n", encoding="utf-8")
    refused = client.post(base + "/confirm", json=dict(token=plan["token"], apply=True))
    assert refused.status_code == 409 and "Inputs changed" in refused.json()["error"]
    assert not any(s["finalized"] for s in client.get("/api/weekly").json()["slots"])
    for route in ("report-preview/assignment", "reports/assignment.csv", "reports/assignment.pdf"):
        assert client.get(f"{base}/{route}", params=dict(version=report["version"])).status_code == 409


def test_preview_refuses_what_a_download_refuses(client):  # noqa: F811
    base, report = mixed(client)
    marker = "RestrictedCanary"
    for params in (
        dict(version=marker), dict(slots=marker), dict(slots="9"), dict(slots=""), dict(layout=marker),
        dict(audience=marker), dict(audience="individual"), dict(audience="individual", instructor=99),
        dict(instructor=0), dict(selection=marker), dict(finalized=True),
    ):
        replies = [client.get(f"{base}/{route}", params=dict(dict(version=report["version"]), **params))
                   for route in ("report-preview/assignment", "reports/assignment.csv", "reports/assignment.pdf")]
        assert replies[0].status_code in (400, 409)
        assert len({(r.status_code, r.text) for r in replies}) == 1 and marker not in replies[0].text


@pytest.mark.parametrize("grouped", [False, True])
def test_page_breaks_keep_bookings_whole_and_repeat_the_heading(grouped):
    records = [dict(
        dict.fromkeys(review_reports.SCHEDULE + review_reports.MANAGEMENT, ""),
        date="2026-09-07", weekday="Monday", start=f"{16 + n // 40}:00", review_state="Finalized", status="Assigned",
        booking_type="Semi-private", class_id=f"C{n:03}", instructor_id=f"00{n // 40}", instructor_name=f"Coach {n // 40}",
        swimmer_1_id=f"A{n:03}", swimmer_1_name=f"First{n:03}", swimmer_2_id=f"B{n:03}", swimmer_2_name=f"Second{n:03}",
    ) for n in range(80)]
    printed = pages(review_reports.pdf_bytes("assignment", records, grouped))
    assert len(printed) > 3
    headings = {review_reports.heading(row, grouped) for row in records}
    seen = []
    for number, page in enumerate(printed, 1):
        assert f"Page {number}" in page and any(cell.endswith("Finalized") for cell in page[:4] + page[-4:])
        body = [cell for cell in page if cell not in (f"Page {number}", "Assignment schedule", "80 bookings", "Finalized")
                and not cell.startswith("Assignment schedule ")]
        # The section is named at the top, and never alone at the bottom.
        assert body[0] in headings and body[-1] not in headings
        text = " ".join(page)
        here = re.findall(r"First(\d{3})", text)
        assert here == re.findall(r"Second(\d{3})", text) == re.findall(r"C(\d{3})", text)
        seen += here
    assert seen == [f"{n:03}" for n in range(80)]


def test_a_booking_longer_than_a_page_still_prints():
    row = dict(dict.fromkeys(review_reports.SCHEDULE + review_reports.MANAGEMENT, ""),
               date="2026-09-07", weekday="Monday", start="16:00", review_state="Draft", status="Assigned",
               class_id="001", swimmer_1_id="002", warnings=" | ".join(f"Warning {n:04}" for n in range(1500)))
    printed = pages(review_reports.pdf_bytes("analysis", [row], False))
    assert len(printed) > 1
    assert re.findall(r"Warning (\d{4})", " ".join(cell for page in printed for cell in page))[-1] == "1499"
    assert all("2026-09-07 Monday 16:00" in page for page in printed)
