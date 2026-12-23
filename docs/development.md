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
See the [Matching preview guide](../renderer/README.md) for the optional React
build, isolated Electron launch, rollback and parity checks.

## Environment variables

| Variable | Default | Effect | Read in |
|---|---|---|---|
| `AQUA_APP_DATA_DIR` | Repository root from source; the Electron data folder under Electron | Writable root for the database, settings, jobs, logs and resources. `--data-dir` overrides it. Electron replaces it for its backend; `python start.py` passes it on as `AQUA_USER_DATA` if that is unset. | [app_paths.py](../core/app_paths.py), [start.py](../start.py) |
| `AQUA_USER_DATA` | The [deployed setting](work-pc-setup.md#use-a-different-data-folder), then `%LOCALAPPDATA%\AquaEssence` on Windows; Electron's `userData` elsewhere | Data folder for one launch, including Electron's profile. Wins over `--user-data-dir` and the deployed setting. Startup stops unless it is an absolute path below a filesystem root and outside the installation. `python start.py --data-dir` sets it. | [storage-location.cjs](../desktop/storage-location.cjs), [start.py](../start.py) |
| `AQUA_PYTHON_EXECUTABLE` | The interpreter running `start.py`; otherwise `python.exe` on Windows, `python3` elsewhere | Python that Electron uses for the source backend. Packaged builds ignore it. | [backend-process.cjs](../desktop/backend-process.cjs) |
| `AQUA_RENDERER` | `legacy` | Electron sets this for its backend on each launch. Only the `--react-renderer` switch selects `react`, which requires a launch token and local build. | [main.cjs](../desktop/main.cjs), [server.py](../backend/server.py) |
| `AQUA_LAUNCH_TOKEN` | Unset: no token check | Requires `X-Aqua-Launch-Token` on every route except `/api/health` and `/api/ready`, refuses `--dev-browser` and makes a bare `python start.py` run the backend instead of Electron. The packaged backend will not start without it. Electron and the test harness set a new one per launch. | [launch_auth.py](../backend/launch_auth.py) |
| `AQUA_LOG_DIR` | `logs/` under the app-data root | Log directory. Leave it unset on a work PC so logs stay with the other data. | [aqua_logging.py](../core/aqua_logging.py) |
| `AQUA_LOG_LEVEL` | `INFO` | Log level, such as `DEBUG` or `WARNING`. Unknown names mean `INFO`. | [aqua_logging.py](../core/aqua_logging.py) |
| `AQUA_JOB_RETENTION_DAYS` | `30` | Days before job folders expire. `0` expires them at the next cleanup; blank, negative or non-integer values use the default. | [retention.py](../core/retention.py) |
| `AQUA_LOG_RETENTION_DAYS` | `14` | The same for log files. | [retention.py](../core/retention.py) |
| `AQUA_SMOKE_GUI` (test only) | Unset: test skipped | `1` runs the packaged GUI smoke test, which opens a window. Needs Windows and a build. | [test_packaged_smoke.py](../backend/tests/test_packaged_smoke.py) |
| `AQUA_SMOKE_URL` (test only) | None; required | URL of an isolated synthetic backend for the standalone `*.smoke.cjs` scripts. | [desktop/tests](../desktop/tests/) |

`AQUA_RENDERER_REPORT=` in the renderer smoke is an output prefix, not a variable.

## Python entry points

Run these from the repository root with the environment active. "By path"
means `python path/to/file.py` instead of `python -m`.

| Command | Purpose | By path |
|---|---|---|
| `python start.py` | Electron app; `--dev-browser` or `--no-browser` for source work | Script only |
| `python -m backend.server` | Same launcher and options | Works |
| `python -m backend.solver_worker REQUEST RESULT` | Isolated solver worker | **Fails** |
| `python -m solvers.python_cpsat.solver_wrapper REQUEST RESULT` | Solver run for one `request.json` | Works |
| `python -m core.profiles.generate_profiles REQUEST OUTPUT_DIR` | Review profiles | **Fails** |
| `python -m solvers.python_cpsat.engine --data-dir DIR` | Legacy per-swimmer CLI, not app behavior | **Fails** (`engine/main.py`) |
| `python -m data_generation.acceptance_fixtures` | Synthetic acceptance inputs | **Fails** |
| `python -m data_generation.reconcile_fixed_roster INPUTS JOB` | Check a job against its inputs | **Fails** |
| `python -m data_generation.generate_sized --num-instructors N --output DIR` | Size-controlled dataset | **Fails** |
| `python -m data_generation.run_all` | Legacy synthetic pipeline into `data/generated/` | Works |
| `python -m data_generation.generate_demo_matching` | Rewrite the [demo fixtures](../examples/demo/README.md) | Works |
| `python -m data_generation.generate_demo_source` | Rewrite the demo database inputs | Works |
| `python -m data_generation.generate_reference_data` | Reference tables; `--force` overwrites | Works |
| `python scripts/NAME.py` | [Maintenance and release tools](../scripts/README.md) | Works, as does `-m scripts.NAME` |

The other `data_generation/generate_*` modules are pipeline steps without
argument parsing: any argument, including `--help`, runs them and writes files.
Use `run_all`.

Packaging tools run **by path only**, because the installed `packaging` library
shadows the folder under `-m`:

- `python packaging/pyinstaller/generate_release_metadata.py --output DIR`
  (needs an environment matching the Windows runtime lock)
- `python packaging/pyinstaller/smoke_solver.py BACKEND_EXE`
- `python packaging/smoke/packaged_smoke.py [BACKEND_EXE]`
- `python packaging/smoke/electron_gui_smoke.py [APP_EXE]` (Windows only)

`packaging/pyinstaller/backend_entry.py` is PyInstaller input and fails both
ways from source.

## Verification

Use the activated interpreter to run the Python tests, Ruff and mypy.

```powershell
python -m pytest -q
python -m ruff check .
python -m mypy
```

Ruff targets the Python 3.14 syntax version pinned in [`.python-version`](../.python-version).

Mypy checks `backend/`, `core/` and `solvers/` outside test directories, using
the Windows platform on every host. The existing module exemptions in
[`mypy.ini`](../mypy.ini) may only shrink.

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
not verify app behavior. Before comparing results across a change, read
[comparing runs](CP_SAT_specification.md#comparing-runs).

## Architecture and ownership

- `backend/` owns the FastAPI host, services, persistence, and API routes.
- `frontend/` owns the main browser renderer and XAI assets.
- `renderer/` owns the opt-in React preview and its independent build.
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
  Keep solver settings, confidence and review thresholds, age and pairing
  limits, input ranges and note boosts in
  `solvers/python_cpsat/engine/config.py`.
- Use `Path.is_relative_to()` for containment checks.
- Keep settings writes atomic through the storage service.
- Add SQLite changes as ordered migrations; never edit a released migration.
- Register new solver flags in `core/flag_vocabulary.json`.
- Keep the solver worker in a separate process with bounded timeout and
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
