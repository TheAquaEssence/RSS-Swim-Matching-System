# Development checks

Run commands from the repository root in PowerShell. Use Python 3.14 and
Node.js 24 for development and Windows packaging.

## Setup and launch

Activate the project virtual environment. For a fresh checkout, follow the
[developer guide](../development.md) to create it. Install dependencies as needed.

```powershell
python -m pip install -r requirements-dev.txt
npm --prefix desktop ci
```

For browser development, launch the backend with a fresh data directory.
Use [synthetic inputs](../../examples/demo/) for manual checks.

```powershell
$scratch = Join-Path ([IO.Path]::GetTempPath()) ("aqua-" + [guid]::NewGuid())
python start.py --no-browser --data-dir $scratch
```

For the Electron shell, run `npm --prefix desktop start`. See
[launch instructions](../RUN_APP.md) for authentication and data paths.

## Verify the change

1. Pick the relevant test from the [task map](README.md). Add or update
   regression coverage for behavior changes. Run the focused test while
   iterating, for example `python -m pytest -q backend/tests/test_run_lifecycle.py`
   for Keep/Reassign or restart recovery.
2. After an implementation batch, run the complete Python suite and Ruff.

   ```powershell
   python -m pytest -q
   python -m ruff check .
   ```

3. For desktop changes, also run the shell tests and syntax checks.

   ```powershell
   npm --prefix desktop test
   npm --prefix desktop run check
   ```

4. For renderer changes, exercise the affected workflow with synthetic data.
   The desktop test script selects `*.test.cjs` and skips standalone
   `*.smoke.cjs` scripts. For packaging changes, follow the
   [Windows build and renderer smoke instructions](../../packaging/electron/README.md)
   on a fresh build of the changed source. Report installer and upgrade checks
   separately from source tests.

For documentation changes, resolve edited links relative to each file, check
commands against their entry points and keep the root guide under 4,000 bytes.

## Verify a fixed-roster handoff

Use a fresh clone of the chosen commit. Record `git rev-parse HEAD` and check
that `git status --porcelain` is empty before setup. Install the dependencies
above and use a new application-data directory for the checks.

```powershell
$env:AQUA_APP_DATA_DIR = Join-Path ([IO.Path]::GetTempPath()) ("aqua-" + [guid]::NewGuid())
python --version
node --version
python -m pytest -q backend/tests/test_application_factory.py
foreach ($suite in "jackrabbit_roster","partial_run","run_lifecycle","swimmer_editor","matching_trust") {
    python -m pytest --collect-only -q "backend/tests/test_$suite.py"
    if ($LASTEXITCODE -ne 0) { throw "Failed to collect $suite" }
}
```

The factory checks cover the current swimmer and latest-result routes, the
renderer scripts and missing regression files. Record collection counts and
run the full Python, Ruff and desktop checks above. Report skips and keep
Windows installer verification separate.
