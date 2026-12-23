"""Open a standalone worker result as a private one-slot review."""

import hashlib
import json
import secrets
import shutil

from backend.services.assignment_choice import link_instructors
from backend.services.booking_review import build_bookings, draft_state, staff_names
from backend.services.review_actions import fingerprint, personality_types
from backend.services.slot_review import rows
from core.reference_snapshot import REFERENCE_KEYS


def from_job(job, root, settings):
    manifest = json.loads((job / "inputs/manifest.json").read_text(encoding="utf-8"))
    payload = json.loads((job / "result.json").read_text(encoding="utf-8"))

    def copy(key, dest):
        record = manifest["files"][key]
        source = (job / record["snapshot"]).resolve()
        if not source.is_relative_to(job.resolve()):
            raise ValueError
        data = source.read_bytes()
        if hashlib.sha256(data).hexdigest() != record["sha256"]:
            raise ValueError
        dest.write_bytes(data)

    folder = root / "slot_0"
    folder.mkdir()
    for name, target in (("classes", "classes"), ("swimmers", "confirmed"), ("instructors", "instructors")):
        copy("effective_" + name, folder / (target + ".csv"))
    for key in REFERENCE_KEYS:
        dest = root / (key + ".csv")
        copy(key, dest)
        settings["last_selected_files"][key] = str(dest)
    if "historical_pairings" in manifest["files"]:
        copy("historical_pairings", root / "history.csv")
    shutil.copyfile(job / "classes_filled.csv", folder / "classes_filled.csv")
    classes = rows(folder / "classes.csv")
    staff = rows(folder / "instructors.csv")
    pool = [r["instructor_id"] for r in staff]
    membership = {
        r["class_id"]: [sid for sid in (r.get("swimmer_1_id"), r.get("swimmer_2_id")) if sid] for r in classes
    }
    first = classes[0]
    terms = {r.get("session", "") for r in classes}
    summary = payload["summary"]
    slot = dict(
        index=0,
        weekday=first["day_of_week"],
        start=first["start_time"],
        date=first.get("start_date", ""),
        term=next(iter(terms)) if len(terms) == 1 and all(terms) else "Term missing or conflicting",
        available=len(pool),
        membership=membership,
        existing=[dict(class_id=r["class_id"], instructors=original) for r in classes
                  if (original := json.loads(r.get("original_assignments") or "[]"))],
        linked_instructors={r["class_id"]: ids for r in classes if (ids := link_instructors(r))},
        classes=len(classes),
        bookings=sum(map(bool, membership.values())),
        enrolled=sum(map(len, membership.values())),
        assigned_groups=len(payload["matches"]),
        messages=[],
        exported=True,
        score_summary=summary,
        stale=False,
        finalized=False,
        changes=[],
        invalid={},
        status="review" if payload["unassigned"] else "complete",
        review_state="Draft",
    )
    slot["results"] = build_bookings(
        slot, payload, {r["class_id"]: "keep" for r in classes if r.get("instructor_id")}
    )
    slot["held"] = sum(any(i["level"] == "block" for i in b["issues"]) for b in slot["results"].values())
    slot["shortage"] = summary.get("capacity_shortage", 0)
    slot["other_unassigned"] = slot["bookings"] - slot["assigned_groups"] - slot["held"] - slot["shortage"]
    slot["review_state"] = draft_state(slot)
    choice = manifest.get("assignment_choice")
    report = dict(
        types=personality_types(settings),
        staff=staff_names(staff),
        id=root.name,
        source_job=job.name,
        pool=pool,
        shared=True,
        monday="selection",
        # A choice for each booking has no single value here. The locks on the bookings show it.
        choice=choice if isinstance(choice, str) else None,
        slots=[slot],
        saved=False,
        warnings=[],
        history_source=manifest["history"]["source"],
        history=(root / "history.csv").exists(),
        history_edits=manifest["history"].get("edits", []),
        selected_session_ids=manifest["history"]["session_ids"],
        phase="finished",
        version=secrets.token_hex(16),
    )
    return dict(root=root, report=report, settings=settings, inputs=fingerprint(root, [slot]))
