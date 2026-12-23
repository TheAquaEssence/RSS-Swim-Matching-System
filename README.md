# Aqua Essence 0.2.0

Aqua Essence is a local-first desktop application that matches swimmers with
instructors for the Ready, Set, Swim! youth program. It combines continuity,
hard safety and qualification constraints, compatibility scoring, slot
optimization, and explainable review output.

For this release, one run assigns instructors to already booked individuals
and pairs in **one 30-minute time slot**. Swimmer groups are fixed; instructor
assignments normally start blank. Before matching, the app lists existing
instructors and asks whether to keep or reassign them. Cancel leaves the source
unchanged. Keeping assignments requires complete profiles, qualifications and capacity.
The supplied instructor pool is already available
for that slot. The app does not create pairs, change bookings, or schedule shifts.
Legal assignments below 50/100 compatibility are included and flagged for review;
qualification constraints still apply.

In the desktop workspace, [Select slots](docs/jackrabbit-exporter.md#detected-slots)
accepts any non-overlapping selection from one bundle. Confirm one pool
across the selection. The dated weekly pilot remains a separate command-line tool. This
workspace keeps results separate from the latest single-slot run.

The booked swimmers on each class row define the group; a swimmer file's legacy
`pair_id` does not change it.
Fixed-roster runs match complete groups while leaving groups with missing
required information intact and unassigned, with specific review reasons.
Swimmer levels do not affect matching pending manager review. An age gap over
two years is a warning. Synthetic tests cover
[partial runs](backend/tests/test_partial_run.py) and
[pair rejection](backend/tests/test_roster_validation.py). Verification with a
real Jackrabbit export remains open in
[#18](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/18).
Missing swimmer type does not block matching: Non-Response / Unknown is used
and the result is flagged for the manager to allocate a type. General notes never affect matching.
Incomplete instructor profiles stay in the pool, and an unknown qualification
rules them out only for bookings that need it. Saved instructor profiles can
only supply instructors in the selected pool; trial assignments are not
automatically saved as teaching history.

The [user manual](USER_MANUAL.md) covers swimmer edits, history choices and
result review. The [product contract](docs/product-contract.md) records
confirmed decisions, archive/release discrepancies and remaining work. The
intended two-file operator workflow still needs its swimmer-profile format
resolved; the current candidate retains a separate swimmers input.

Aqua Essence 0.2.0 targets Windows and packages the React interface,
FastAPI backend, and Python solver inside an Electron application. Operational
data stays on the user's machine.

## Status

The desktop architecture and Windows packaging are implemented, with earlier
installation/removal validation. Fixed-roster imports, assignment choices,
current-run history, reference snapshots and last-result recovery are implemented.
Operational readiness still requires workflow acceptance, remaining data-model
clarifications and testing a freshly built installer. Publication also requires closing the recorded
privacy gate and publishing a version-matched installer/checksum. Code signing
is deferred to [#82](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/82).
See the [product contract](docs/product-contract.md) and
[release posture](docs/decisions.md#release-posture).

## How it works

```text
Electron desktop shell
└── loopback-only FastAPI backend
    ├── local settings and SQLite persistence
    ├── generation and XAI APIs
    └── isolated Python matching worker
        ├── validated Keep assignments and eligible claims
        ├── coverage, continuity and compatibility optimization
        └── explanations and review flags
```

The solver never relaxes these hard constraints:

- instructor capacity;
- adapted-capability routing;
- baby and adult qualification routing;
- age-gap warnings for fixed pairs and individual teaching qualifications.

See [Architecture](docs/architecture.md) and
[Matching Rules](docs/matching-process-rules-and-guidelines.md) for the full
contracts.

## Install on Windows

Run the supplied **Aqua Essence** setup executable once. Open **Aqua Essence**
from the Start menu or desktop shortcut. Python, Electron and the solver are
bundled. See [starting the app](USER_MANUAL.md#2-starting-the-app).

## Run the Electron desktop app from source

Follow the [Windows contributor setup](docs/development.md#windows-contributor-setup)
for Python 3.14, Node.js 24 and the locked desktop dependencies. From the
repository root with the virtual environment active, start Electron.

```powershell
npm --prefix renderer run build
python start.py
```

Electron opens the workspace in its own window and closes the local service
on exit. Staff use the installed desktop shortcut. For development and
automated testing, see [source launch options](docs/RUN_APP.md#source-development)
and the [synthetic demo](examples/demo/README.md).

## Verify

Follow the [development guide](docs/development.md#verification) for full
Python discovery, Ruff, desktop checks and links to Windows package verification.

## Repository map

| Path | Responsibility |
|---|---|
| `backend/` | FastAPI composition, API routers, services, persistence, security, and process management |
| [`renderer/`](renderer/README.md) | React workspace, typed API client, explanations, styles and tests |
| `solvers/python_cpsat/` | Sole production matching engine and worker entry point |
| `core/` | Shared scoring, flags, profiles, and logging |
| `desktop/` | Electron main process, preload boundary, and desktop tests |
| `packaging/` | PyInstaller, Electron Builder, release metadata, and packaged smoke tests |
| `data_generation/` | Synthetic-data tooling |
| `examples/demo/` | Reproducible tracked demonstration data |
| `scripts/` | Classified administrative and release utilities |
| `docs/` | Current specifications, operations guides, plans, and historical records |

The Jackrabbit browser extension is maintained separately in the private
[TheAquaEssence/jackrabbit-exporter](https://github.com/TheAquaEssence/jackrabbit-exporter)
repository pending public-release review. The development importer accepts
Jackrabbit Exporter 1.1.0 [bundle versions 1 and 2](docs/jackrabbit-exporter.md). The downloaded JSON bundle contains CSV payloads; there
is no source-code or runtime dependency between the projects.

## Privacy and security

Operational swimmer, instructor, enrollment, medical, session, job, report,
and log data is private. Never commit it or place it in issues, pull requests,
prompts, screenshots, fixtures, or release artifacts. Use synthetic data and
invented identifiers.

- [Privacy and data retention](docs/privacy-and-data-retention.md)
- [Security policy](SECURITY.md)
- [Persistence safety](docs/persistence-safety.md)

## Documentation

- [Documentation index](docs/README.md)
- [User manual](USER_MANUAL.md)
- [Developer guide](docs/development.md)
- [Architecture](docs/architecture.md)
- [Contributing](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md)
- [Versioning policy](docs/versioning.md)

## License

Licensed under the [MIT License](LICENSE). Bundled dependency notices are in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
