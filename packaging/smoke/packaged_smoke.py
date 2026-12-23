"""End-to-end smoke workflow for the packaged (PyInstaller-frozen) backend.

Runs the frozen ``aqua-backend.exe`` exactly the way the Electron shell does:
disposable application-data directory, per-launch capability token in the
environment, free loopback port. It selects a disposable synthetic roster,
exercises assignment review and matching, compares the completed results and
CSV exports, opens the XAI dashboard, previews an instructor import, and
finally requests authenticated shutdown.

Isolation guarantees asserted by the run:
  * the installation directory has the same file set, sizes and mtimes before
    and after the run;
  * all runtime writes land under the disposable app-data directory;
  * neither the backend child nor any solver worker survives shutdown.

The launch token and absolute private paths are never included in log or
assertion text; failures reference file *names* and counts only.

Standalone use (from the repository root):

    python packaging/smoke/packaged_smoke.py [path\\to\\aqua-backend.exe]

This directory is intentionally not an importable package (the name would
shadow the PyPI ``packaging`` distribution); the pytest wrapper loads this
file by path.
"""

from __future__ import annotations

import csv
import io
import json
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

_REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
if str(_REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPOSITORY_ROOT))

from backend.process_harness import BackendProcessError, BackendProcessHarness, BackendResponse  # noqa: E402

BACKEND_IMAGE_NAME = "aqua-backend.exe"
ELECTRON_IMAGE_NAME = "Aqua Essence.exe"
PACKAGED_BACKEND_CANDIDATES = (
    Path(".dist/electron/win-unpacked/resources/backend/aqua-backend.exe"),
    Path(".dist/pyinstaller/aqua-backend/aqua-backend.exe"),
)
GENERATE_TIMEOUT_SECONDS = 300.0
# The route rate-limits consecutive successful runs from their start time.
GENERATE_INTERVAL_SECONDS = 5.1
JSON_HEADERS = {"Content-Type": "application/json"}
SYNTHETIC_IMPORT_CSV = "instructor_id,first_name,last_name\n900001,Smoke,Tester\n"
ASSIGNMENT_FIXTURE_PATH = Path(__file__).with_name("assignment_fixture.json")


class SmokeFailure(AssertionError):
    """A smoke step failed. Messages contain no secrets or private paths."""


@dataclass
class SmokeReport:
    """Redacted, shareable outcome of one packaged-backend smoke run."""

    backend_variant: str = ""
    steps: list[str] = field(default_factory=list)
    match_count: int = 0
    unassigned_count: int = 0
    generate_seconds: float = 0.0
    total_seconds: float = 0.0
    backend_exit_code: int | None = None
    install_tree_files: int = 0

    def record(self, step: str) -> None:
        self.steps.append(step)

    def summary(self) -> str:
        lines = [
            f"packaged backend smoke ({self.backend_variant})",
            *(f"  ok: {step}" for step in self.steps),
            f"  matches={self.match_count} unassigned={self.unassigned_count}",
            f"  generate={self.generate_seconds:.1f}s total={self.total_seconds:.1f}s",
            f"  backend exit code={self.backend_exit_code}",
            f"  install tree unchanged ({self.install_tree_files} files)",
        ]
        return "\n".join(lines)


def find_packaged_backend(repository_root: Path | None = None) -> Path | None:
    """Return the first available frozen backend executable, or ``None``."""

    root = repository_root or _REPOSITORY_ROOT
    for candidate in PACKAGED_BACKEND_CANDIDATES:
        path = root / candidate
        if path.is_file():
            return path
    return None


def installation_root(backend_executable: Path) -> Path:
    """Return the directory tree that must stay untouched by a smoke run."""

    backend_executable = backend_executable.resolve()
    parents = backend_executable.parents
    # Electron layout: <install>/resources/backend/aqua-backend.exe
    if parents[0].name == "backend" and parents[1].name == "resources":
        return parents[2]
    # Standalone PyInstaller layout: <install>/aqua-backend.exe
    return parents[0]


def snapshot_tree(root: Path) -> dict[str, tuple[int, int]]:
    """Map relative file paths to (mtime_ns, size) for write-isolation checks."""

    state: dict[str, tuple[int, int]] = {}
    for path in root.rglob("*"):
        if path.is_file():
            stat = path.stat()
            state[str(path.relative_to(root))] = (stat.st_mtime_ns, stat.st_size)
    return state


def list_image_pids(image_name: str) -> set[int]:
    """Return the PIDs of running processes with the given image name (Windows)."""

    if sys.platform != "win32":
        return set()
    completed = subprocess.run(
        ["tasklist", "/FO", "CSV", "/NH", "/FI", f"IMAGENAME eq {image_name}"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    pids: set[int] = set()
    for line in completed.stdout.splitlines():
        parts = [part.strip('"') for part in line.strip().split('","')]
        if len(parts) >= 2 and parts[0].lower() == image_name.lower():
            try:
                pids.add(int(parts[1]))
            except ValueError:
                continue
    return pids


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise SmokeFailure(message)


def _class_rows(content: bytes, label: str) -> dict[str, dict[str, str]]:
    rows = {}
    try:
        with io.StringIO(content.decode("utf-8-sig"), newline="") as stream:
            reader = csv.DictReader(stream, strict=True)
            fields = reader.fieldnames or []
            required = {"class_id", "swimmer_1_id", "swimmer_2_id", "instructor_id"}
            _require(required <= set(fields) and len(set(fields)) == len(fields),
                     f"{label}: invalid class CSV header")
            for row in reader:
                class_id = row["class_id"]
                _require(None not in row and None not in row.values(), f"{label}: malformed class row")
                _require(class_id and class_id not in rows, f"{label}: missing or duplicate class_id")
                rows[class_id] = row
    except (UnicodeError, csv.Error):
        raise SmokeFailure(f"{label}: invalid class CSV") from None
    return rows


def verify_assignment_result(source: bytes, expected: dict[str, str], result: dict, export: bytes) -> None:
    """Compare every fixed booking and assignment, using IDs as strings throughout."""

    bookings = _class_rows(source, "source")
    filled = _class_rows(export, "CSV export")
    _require(bookings.keys() == expected.keys() == filled.keys(), "CSV export: class IDs differ from source")
    _require(result.get("ok") is True and result.get("unassigned") == [],
             "generation did not assign the full synthetic roster")
    matches = result.get("matches")
    _require(isinstance(matches, list), "generation is missing the matches array")
    indexed = {}
    for match in matches:
        _require(isinstance(match, dict), "generation contains an invalid match")
        class_id = match.get("class_id")
        _require(isinstance(class_id, str) and bool(class_id), "match is missing its class_id")
        _require(class_id not in indexed, "matches contain a duplicate class_id")
        indexed[class_id] = match
    _require(indexed.keys() == bookings.keys(), "matches: class IDs differ from source")

    for class_id, booking in bookings.items():
        first, second = booking["swimmer_1_id"], booking["swimmer_2_id"]
        match, row = indexed[class_id], filled[class_id]
        if second:
            _require(match.get("type") == "pair"
                     and (match.get("swimmer_1_id"), match.get("swimmer_2_id")) == (first, second),
                     f"match: wrong booked members for class {class_id}")
        else:
            _require(match.get("type") == "individual" and match.get("swimmer_id") == first,
                     f"match: wrong booked members for class {class_id}")
        _require((row["swimmer_1_id"], row["swimmer_2_id"]) == (first, second),
                 f"CSV export: wrong booked members for class {class_id}")
        _require(match.get("instructor_id") == row["instructor_id"] == expected[class_id],
                 f"unexpected instructor in match or CSV export for class {class_id}")


def _post_json(harness: BackendProcessHarness, route: str, body: dict, *, timeout: float) -> BackendResponse:
    return harness.request(route, method="POST", body=json.dumps(body).encode("utf-8"),
                           headers=JSON_HEADERS, timeout=timeout)


def run_assignment_workflow(harness: BackendProcessHarness, work_dir: Path, report: SmokeReport) -> None:
    """Run the same assignment requests against the source or frozen HTTP host."""

    fixture = json.loads(ASSIGNMENT_FIXTURE_PATH.read_text(encoding="utf-8"))
    inputs = work_dir.resolve() / "assignment-inputs"
    inputs.mkdir()
    sources = {name: ("\n".join(lines) + "\n").encode("utf-8") for name, lines in fixture["files"].items()}
    for name, content in sources.items():
        (inputs / name).write_bytes(content)

    def select(roster: str) -> None:
        for purpose, name in (("classes", roster), ("swimmers", "swimmers.csv"),
                              ("instructors", "instructors.csv"), ("historical_pairings", "historical_pairings.csv")):
            picked = _post_json(harness, "/api/pick_file", {"purpose": purpose, "selected_path": str(inputs / name)},
                                timeout=10.0)
            _require(picked.status == 200 and picked.json().get("ok") is True,
                     f"selecting synthetic {purpose} CSV failed (HTTP {picked.status})")

    def check_source_bytes() -> None:
        for name, content in sources.items():
            _require((inputs / name).read_bytes() == content, f"generation changed the source {name}")

    history = {"history_source": "csv", "selected_session_ids": []}
    assigned_roster = "classes-existing.csv"
    expected_review = [
        {"class_id": class_id, "instructors": [[row["instructor_id"], row["instructor_name"]]]}
        for class_id, row in _class_rows(sources[assigned_roster], "source").items() if row["instructor_id"]
    ]
    _require(bool(expected_review), "the existing-assignment fixture has no assignments")

    def request_review() -> str:
        pending = _post_json(harness, "/api/generate", history, timeout=GENERATE_TIMEOUT_SECONDS)
        _require(pending.status == 409, f"assignment review returned HTTP {pending.status}, expected 409")
        review = pending.json()
        _require(review.get("ok") is False and review.get("error_kind") == "assignment_choice_required",
                 "HTTP 409 did not request existing-assignment review")
        _require(review.get("existing_assignments") == expected_review, "review assignments differ from the source")
        fingerprint = review.get("assignment_fingerprint")
        _require(isinstance(fingerprint, str) and bool(fingerprint.strip()), "review fingerprint is missing")
        return fingerprint

    def latest_result() -> dict:
        latest = harness.request("/api/latest_generation_result", timeout=10.0)
        _require(latest.status == 200, f"/api/latest_generation_result returned HTTP {latest.status}")
        return latest.json()

    select(assigned_roster)
    request_review()
    # Cancel is represented over HTTP by leaving the review unanswered.
    latest = latest_result()
    _require(latest.get("ok") is True and latest.get("has_result") is False,
             "an unanswered review produced a latest result")
    jobs = harness.app_data_dir / "jobs"
    _require(not any(jobs.glob("*/result.json")) and not any(jobs.glob("*/classes_filled.csv")),
             "an unanswered review left completed job files")
    check_source_bytes()
    report.record("cancel assignment review: sources unchanged and no completed result")

    last_generate_started = None
    for case in ("keep", "reassign", "blank"):
        roster = "classes-blank.csv" if case == "blank" else assigned_roster
        if case != "keep":
            # A history CSV covers one completed run, so choose it again.
            select(roster)
        if case == "blank":
            _require(not any(row["instructor_id"] or row["instructor_name"]
                             for row in _class_rows(sources[roster], "source").values()),
                     "the blank-assignment fixture has existing assignments")
        if last_generate_started is not None:
            time.sleep(max(0.0, GENERATE_INTERVAL_SECONDS - (time.monotonic() - last_generate_started)))
        body = history if case == "blank" else {
            **history, "assignment_choice": case, "assignment_fingerprint": request_review(),
        }
        last_generate_started = time.monotonic()
        generated = _post_json(harness, "/api/generate", body, timeout=GENERATE_TIMEOUT_SECONDS)
        report.generate_seconds += time.monotonic() - last_generate_started
        _require(generated.status == 200, f"/api/generate ({case}) returned HTTP {generated.status}")
        result = generated.json()
        export_url = result.get("result_files", {}).get("filled_classes_export")
        _require(isinstance(export_url, str) and bool(re.fullmatch(r"/jobs/job_[0-9a-f]{32}/classes_filled\.csv", export_url)),
                 "generation is missing a local filled-classes CSV export URL")
        export = harness.request(export_url, timeout=15.0)
        _require(export.status == 200, f"filled-classes CSV export returned HTTP {export.status}")
        expected = fixture["expected_instructors"][case]
        verify_assignment_result(sources[roster], expected, result, export.body)
        report.record(f"/api/generate and CSV export preserve class IDs, members and assignments ({case})")

        latest = latest_result()
        _require(latest.get("has_result") is True
                 and latest.get("result_files", {}).get("filled_classes_export") == export_url,
                 "latest result does not point to the completed generation")
        verify_assignment_result(sources[roster], expected, latest, export.body)
        check_source_bytes()
        report.match_count = len(result["matches"])
        report.unassigned_count = len(result["unassigned"])
    report.record("/api/latest_generation_result matches the generate responses")


_DIAGNOSTIC_LOG_LINES = 40
_DIAGNOSTIC_LINE_LIMIT = 400


def _redact(text: str, app_data_dir: Path, install_root: Path, launch_token: str | None) -> str:
    replacements = {}
    for directory, placeholder in ((app_data_dir, "<app-data>"), (app_data_dir.parent, "<scratch>"),
                                   (install_root, "<install>"), (_REPOSITORY_ROOT, "<repo>")):
        for form in (str(directory), directory.as_posix(), str(directory).replace("\\", "\\\\")):
            replacements[form] = placeholder
    if launch_token:
        replacements[launch_token] = "<token>"
    for needle in sorted(replacements, key=len, reverse=True):
        text = text.replace(needle, replacements[needle])
    return text


def _failure_diagnostics(app_data_dir: Path, install_root: Path, launch_token: str | None) -> str:
    """Bounded, redacted backend-side evidence for a failed smoke step.

    Collects the newest JSONL log lines and any solver job ``result.json``
    error fields from the disposable app-data directory before it is deleted.
    """

    sections: list[str] = []
    log_files = sorted(
        (app_data_dir / "logs").rglob("*.jsonl"),
        key=lambda path: path.stat().st_mtime_ns,
    )
    if log_files:
        newest = log_files[-1]
        raw_lines = newest.read_text(encoding="utf-8", errors="replace").splitlines()
        tail = [_redact(line, app_data_dir, install_root, launch_token)[:_DIAGNOSTIC_LINE_LIMIT]
                for line in raw_lines[-_DIAGNOSTIC_LOG_LINES:]]
        sections.append(
            f"--- log tail ({newest.parent.name}/{newest.name}, last {len(tail)} lines) ---\n"
            + "\n".join(tail)
        )
    jobs_dir = app_data_dir / "jobs"
    if jobs_dir.is_dir():
        for job_dir in sorted(jobs_dir.iterdir()):
            names = sorted(entry.name for entry in job_dir.iterdir())
            sections.append(f"--- job {job_dir.name}: files {names} ---")
            result_path = job_dir / "result.json"
            if result_path.is_file():
                try:
                    result = json.loads(result_path.read_text(encoding="utf-8"))
                except ValueError:
                    sections.append("result.json is not valid JSON")
                else:
                    for key in ("ok", "error", "error_kind", "message", "detail"):
                        if key in result:
                            value = _redact(str(result[key]), app_data_dir, install_root, launch_token)
                            sections.append(f"result.{key}={value[:_DIAGNOSTIC_LINE_LIMIT]}")
    if not sections:
        return "no backend-side diagnostics were written under the app-data directory"
    return "\n".join(sections)


def _check_bundled_demo(backend_executable: Path) -> None:
    """The smoke uses its own roster, so check separately that the demo shipped."""

    demo = backend_executable.parent / "_internal" / "examples" / "demo" / "matching"
    for name in ("classes.csv", "swimmers.csv", "instructors.csv"):
        _require((demo / name).is_file(), f"bundled demo dataset ({name}) is missing from the package")


def run_packaged_smoke(backend_executable: Path, work_dir: Path) -> SmokeReport:
    """Run the full packaged-backend workflow and return a redacted report."""

    backend_executable = backend_executable.resolve()
    report = SmokeReport(
        backend_variant="electron-bundled"
        if backend_executable.parent.name == "backend"
        else "pyinstaller-standalone",
    )
    started = time.monotonic()

    install_root = installation_root(backend_executable)
    work_dir = work_dir.resolve()
    _require(not work_dir.is_relative_to(install_root), "smoke data must be outside the installation directory")
    install_before = snapshot_tree(install_root)
    report.install_tree_files = len(install_before)
    backend_pids_before = list_image_pids(BACKEND_IMAGE_NAME)

    _check_bundled_demo(backend_executable)
    report.record("bundled demo dataset present")

    app_data_dir = work_dir / "smoke-app-data"
    try:
        app_data_dir.mkdir(parents=True)
    except OSError:
        raise SmokeFailure("could not create a fresh smoke app-data directory") from None
    harness = BackendProcessHarness(
        app_data_dir,
        repository_root=_REPOSITORY_ROOT,
        backend_executable=backend_executable,
        startup_timeout=60.0,
    )

    try:
        harness.start()
        report.record("start + /api/ready")

        _require(
            harness.request("/", authenticated=False).status == 401,
            "ordinary browser requests must not open the packaged interface",
        )
        _require(harness.request("/").status == 200, "desktop interface did not load")
        _require(
            harness.request("/api/settings", authenticated=False).status == 401,
            "unauthenticated /api/settings should be rejected with 401",
        )
        _require(
            harness.request("/api/settings").status == 200,
            "authenticated /api/settings should return 200",
        )
        report.record("launch-token auth (401 without header, 200 with)")

        run_assignment_workflow(harness, work_dir, report)

        xai_page = harness.request("/xai/", timeout=15.0)
        _require(xai_page.status == 200, f"/xai/ dashboard page status {xai_page.status}")
        _require(b"<html" in xai_page.body.lower(), "/xai/ did not return an HTML page")
        overview = harness.request("/xai/api/overview", timeout=15.0)
        _require(overview.status == 200, f"/xai/api/overview status {overview.status}")
        overview_payload = overview.json()
        _require(overview_payload.get("ok") is True, "/xai/api/overview payload was not ok")
        _require(
            isinstance(overview_payload.get("summary"), dict),
            "/xai/api/overview payload is missing its summary",
        )
        report.record("/xai/ page + /xai/api/overview")

        export = harness.request("/api/instructors/export", timeout=15.0)
        _require(export.status == 200, f"/api/instructors/export status {export.status}")
        _require(
            "instructor_id" in export.body.decode("utf-8-sig", errors="replace").splitlines()[0],
            "instructors export CSV is missing its header row",
        )
        report.record("/api/instructors/export CSV")

        preview = harness.request(
            "/api/instructors/import/preview",
            method="POST",
            body=json.dumps({"csv": SYNTHETIC_IMPORT_CSV}).encode("utf-8"),
            headers=JSON_HEADERS,
            timeout=15.0,
        )
        _require(preview.status == 200, f"import preview status {preview.status}")
        preview_payload = preview.json()
        _require(preview_payload.get("ok") is True, "import preview payload was not ok")
        _require(
            len(preview_payload.get("new", [])) == 1,
            "import preview did not classify the synthetic instructor as new",
        )
        report.record("/api/instructors/import/preview with synthetic CSV")
    except (SmokeFailure, BackendProcessError, OSError, ValueError) as failure:
        message = _redact(str(failure), app_data_dir, install_root, harness.launch_token)
        diagnostics = _failure_diagnostics(app_data_dir, install_root, harness.launch_token)
        raise SmokeFailure(f"{message}\n{diagnostics}") from None
    finally:
        harness.stop()

    _require(
        harness.process is not None and harness.process.poll() is not None,
        "backend process is still running after authenticated shutdown",
    )
    report.backend_exit_code = harness.process.returncode
    report.record(f"authenticated /api/shutdown (exit code {report.backend_exit_code})")

    leftover = list_image_pids(BACKEND_IMAGE_NAME) - backend_pids_before
    _require(
        not leftover,
        f"{len(leftover)} orphaned backend/solver process(es) survived shutdown",
    )
    report.record("no orphaned backend or solver-worker processes")

    install_after = snapshot_tree(install_root)
    added = sorted(set(install_after) - set(install_before))
    removed = sorted(set(install_before) - set(install_after))
    modified = sorted(
        name for name in set(install_before) & set(install_after)
        if install_before[name] != install_after[name]
    )
    _require(
        not added and not removed and not modified,
        "installation directory changed during the smoke run: "
        f"{len(added)} added, {len(removed)} removed, {len(modified)} modified "
        f"(e.g. {(added + removed + modified)[:3]})",
    )
    report.record("installation directory untouched")

    for relative in ("data/aqua_essence.db", "settings/user_settings.json", "jobs", "logs"):
        _require(
            (app_data_dir / relative).exists(),
            f"expected runtime artifact missing under the app-data directory: {relative}",
        )
    _require(
        any((app_data_dir / "jobs").iterdir()),
        "no solver job directory was written under the app-data directory",
    )
    report.record("runtime writes confined to the disposable app-data directory")

    _require(
        harness.launch_token not in report.summary(),
        "internal error: report text leaked the launch token",
    )
    report.total_seconds = time.monotonic() - started
    return report


def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    if arguments:
        backend_executable = Path(arguments[0])
        if not backend_executable.is_file():
            print("smoke: the supplied backend executable does not exist", file=sys.stderr)
            return 2
    else:
        found = find_packaged_backend()
        if found is None:
            print("smoke: no packaged backend found under .dist/ — build it first", file=sys.stderr)
            return 2
        backend_executable = found

    import tempfile

    with tempfile.TemporaryDirectory(prefix="aqua-smoke-") as scratch:
        try:
            report = run_packaged_smoke(backend_executable, Path(scratch))
        except SmokeFailure as failure:
            print(f"smoke: FAILED — {failure}", file=sys.stderr)
            return 1
    print(report.summary())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
