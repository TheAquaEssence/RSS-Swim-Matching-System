# Aqua Essence 0.2.0

Aqua Essence is a local-first desktop application that matches swimmers with
instructors for the Ready, Set, Swim! youth program. It combines continuity,
hard safety and qualification constraints, compatibility scoring, CP-SAT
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

Fixed-roster runs match complete groups while leaving groups with missing
required information intact and unassigned, with specific review reasons.
Missing swimmer type does not block matching: Non-Response / Unknown is used
and the result is flagged for the manager to allocate a type. Notes are optional.
Incomplete instructor profiles are excluded. Saved instructor profiles can
only supply instructors in the selected pool; trial assignments are not
automatically saved as teaching history.

Use **Edit swimmers** beside the selected swimmer file to enter survey types,
age, current RSS level, adapted needs and notes for this run. Save, then rerun
matching. A fresh import starts with fresh swimmer data. Fixed-roster imports
and generation reject mixed slots and durations other than 30 minutes.

Conflicting unordered teaching history is flagged and excluded from continuity
for the affected swimmer; compatibility matching continues. Each run snapshots
the selected reference tables so later explanations use the same inputs.

See the [product contract](docs/product-contract.md) for confirmed decisions,
the archive/release discrepancies, and the implementation sequence. The intended
two-file operator workflow still needs its swimmer-profile format resolved;
the current candidate retains a separate swimmers input.

Swimmer profiles stay in the imported CSV; a permanent swimmer registry is
deferred. Non-RSS baby levels await company clarification. Fresh runs must use
their supplied historical pairings for continuity without silently carrying over
old stored history. Use **History for this run** or **Use no history** to control
continuity inputs. New bundle imports supply their own archived history; selecting
a different class file clears the previous history selection. The latest completed
result is restored after restart if its files remain valid and available, without
becoming teaching history.

Aqua Essence 0.2.0 targets Windows and packages the existing web interface,
FastAPI backend, and Python solver inside an Electron application. Operational
data stays on the user's machine.

## Status

The desktop architecture and Windows packaging are implemented, with earlier
installation/removal validation. Fixed-roster imports, assignment choices,
current-run history, reference snapshots and last-result recovery are implemented.
Operational readiness still requires workflow acceptance, remaining data-model
clarifications and testing a freshly built installer. Publication also requires closing the recorded
privacy gate and publishing a version-matched installer/checksum. Code signing
is explicitly deferred. See the [product contract](docs/product-contract.md)
and [release checklist](docs/plans/2026-07-17-electron-migration-checklist.md).

## How it works

```text
Electron desktop shell
└── loopback-only FastAPI backend
    ├── local settings and SQLite persistence
    ├── generation and XAI APIs
    └── isolated Python CP-SAT worker
        ├── continuity pass
        ├── constrained assignment optimization
        └── explanations and review flags
```

The solver never relaxes these hard constraints:

- instructor capacity;
- adapted-capability routing;
- baby and adult qualification routing;
- paired-swimmer age and RSS-level compatibility.

See [Architecture](docs/architecture.md) and
[Matching Rules](docs/matching-process-rules-and-guidelines.md) for the full
contracts.

## Run the Electron desktop app from source

Python 3.14 and Node.js 24 are the supported development and packaging
versions. Install both dependency sets, then start Electron from the repository
root:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
npm --prefix desktop ci
npm --prefix desktop start
```

Electron launches the FastAPI backend with browser opening disabled, waits for
readiness, and displays the same loopback-served interface inside a hardened
desktop window. Closing the window shuts down the backend.

For browser-only development, run `python start.py`; that command deliberately
opens the interface in the system's default browser. Use `python start.py
--no-browser` to start only the backend. The tracked synthetic demonstration
dataset under `examples/demo/` is safe for development and evaluation.
Detailed options are in [How to Run the App](docs/RUN_APP.md).

## Verify

```powershell
python -m ruff check .
python -m pytest -q solvers/python_cpsat/engine/tests/ core/scoring/tests/ core/tests/ backend/tests/ frontend/xai_dashboard/tests/ solvers/tests/ data_generation/tests/

Set-Location desktop
npm test
npm run check
```

Contributor setup and package-specific checks are documented in the
[Development Guide](docs/development.md).

## Repository map

| Path | Responsibility |
|---|---|
| `backend/` | FastAPI composition, API routers, services, persistence, security, and process management |
| `frontend/` | Main renderer, feature modules, styles, and XAI interface |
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
repository pending public-release review. Aqua Essence 0.2.0 supports
Jackrabbit Exporter 1.1.0 through bundle contract version 1
(`format_version: 1`). The downloaded JSON bundle contains CSV payloads; there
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
