# Development Guide

This is the canonical contributor guide; other guides link here.
Windows is the supported packaging platform for version 1.

## Windows contributor setup

Put Python [3.14](../.python-version) and Node.js 24 with npm on `PATH` to
match CI and Windows packaging. Run these commands in PowerShell from the
root of a clean checkout. Both status checks should print nothing. Setup
leaves dependency manifests and lockfiles unchanged.

```powershell
git status --porcelain
python --version
node --version
npm --version
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -c "import sys; print(sys.executable)"
python -m pip install -r requirements-dev.txt
python -m pytest --version
python -m ruff --version
npm --prefix desktop ci
git status --porcelain
```

Confirm `sys.executable` ends in `.venv\Scripts\python.exe`. Both npm
installs use the [desktop lockfile](../desktop/package-lock.json). The local
install runs `postinstall` to download Electron. CI runs `npm ci --ignore-scripts`
in `desktop/` for desktop source checks.

## Run the application

With `.venv` active, run `python start.py` for Electron.
Use `python start.py --dev-browser` for [browser-only development](RUN_APP.md#browser-only-development).

## Verification

Use the activated interpreter for full Python discovery and Ruff.

```powershell
python -m pytest -q
python -m ruff check .
```

For Electron changes, run the desktop tests and syntax checks.

```powershell
npm --prefix desktop test
npm --prefix desktop run check
```

Record tool versions, skip counts and reasons. Add `-rs` to pytest to show
skip reasons. See [renderer workflow checks](agents/checks.md#verify-the-change)
and the [Windows build and packaged smoke guide](../packaging/electron/README.md).

To verify matching end to end, [run the demo headless](../examples/demo/README.md#run-headless)
through the app API, which dispatches through `solver_wrapper.py`.
`python -m solvers.python_cpsat.engine` is the legacy per-swimmer CLI and does
not verify app behavior.

## Architecture and ownership

- `backend/` owns the FastAPI host, services, persistence, and API routes.
- `frontend/` owns the main browser renderer and XAI assets.
- `solvers/python_cpsat/` is the sole production solver.
- `core/` owns shared scoring, flags, profiles, and logging.
- `data_generation/` and `examples/demo/` contain synthetic development data.
- `desktop/` owns the Electron process and trusted preload boundary.
- `packaging/` owns PyInstaller, Electron Builder, release metadata, and smoke
  harnesses.
- `scripts/` contains explicitly classified administrative and release tools;
  see `scripts/README.md` before using them.

The complete component and process boundaries are documented in
[architecture.md](architecture.md), with current product decisions in
[decisions.md](decisions.md). Matching policy belongs in
[matching-process-rules-and-guidelines.md](matching-process-rules-and-guidelines.md),
not in developer instruction files.

## Engineering rules

- Preserve the four hard constraints documented in the matching rules.
- Read production loader CSVs through `DataLoader._read_csv()`. Preserve string
  IDs, path contracts and artifact allowlists. Use dataclasses for domain objects.
- Generate job IDs with `f"job_{secrets.token_hex(16)}"`.
- Keep scoring weights and normalization bounds in `core/scoring/config.py`.
  Keep CP-SAT settings, confidence and review thresholds, age and pairing
  limits, input ranges and note boosts in
  `solvers/python_cpsat/engine/config.py`.
- Use `Path.is_relative_to()` for containment checks.
- Keep settings writes atomic through the storage service.
- Add SQLite changes as ordered migrations; never edit a released migration.
- Register new solver flags in `core/flag_vocabulary.json`.
- Keep the CP-SAT worker in a separate process with bounded timeout and
  shutdown behavior.
- Keep Electron renderer isolation enabled and expose only validated preload
  operations.
- Add or update tests with behavior changes.

## Private-data rules

Operational swimmer, instructor, enrollment, medical, session, job, report,
and log data is private. Never place it in source control, fixtures, issues,
pull requests, prompts, screenshots, or build artifacts. Use synthetic data
and invented identifiers. See [privacy-and-data-retention.md](privacy-and-data-retention.md).

## Change workflow

Keep commits focused. Do not stage unrelated working-tree changes. Run the
relevant focused tests while iterating and the complete gates before
publishing. See the root [CONTRIBUTING.md](../CONTRIBUTING.md) for review and
security-reporting expectations.
