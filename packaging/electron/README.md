# Windows Electron package

The Windows release combines the hardened Electron shell with the frozen
PyInstaller backend. `electron-builder` is pinned exactly in
`desktop/package-lock.json`; generated installers and unpacked trees remain in
the ignored `.dist/electron/` directory.

## Build

From the repository root, install the Python packaging requirements and run:

```powershell
python -m pip install -r requirements-packaging.txt
./packaging/electron/build_windows.ps1
```

The script freezes the backend, restores renderer and desktop dependencies,
builds the opt-in React preview and its bundled dependency licenses,
runs desktop tests and syntax checks, creates an unpacked Windows application
and an NSIS installer, and audits the unpacked resource tree. For a deliberate
local rebuild, `-SkipBackend` or `-SkipInstall` can reuse an already verified
backend or `node_modules` directory.

Expected outputs:

- `.dist/electron/win-unpacked/Aqua Essence.exe`
- `.dist/electron/Aqua-Essence-Setup-<version>-<arch>.exe`

## Packaged renderer smoke

The smoke first starts with the default React renderer, checks the online Import page,
stylesheet and authentication, then quits and restarts with `--legacy-renderer` on
the same disposable profile. The rollback option applies to one launch.

The smoke driver uses Python with `requirements-dev.txt` to extract saved PDF
text. The packaged application itself does not require an installed Python.

After building, run the critical operator workflow against the real packaged
renderer from `desktop/`:

```powershell
cd desktop
npm run smoke:renderer
```

The Playwright Core harness uses Electron's bundled Chromium. It creates a
synthetic roster and drives input selection and picker cancellation through the
preload and main-process dialog bridge. It checks backend readiness, the Cancel,
Keep and Reassign choices, generation from blank assignments, rendered results,
profile review, XAI overview and Match Explorer. It previews and cancels an
instructor CSV import, then applies it and verifies the rendered rows and the
records in the disposable SQLite database. It saves authenticated CSV and PDF
exports through the main-process download bridge and compares class IDs, booked
members and instructor IDs with the source roster.

Only the Windows dialog responses are supplied by the harness through its
Playwright connection to the launched Electron main process. The packaged
application has no dialog test hook. The local npm command retains screenshots and
exports under `.dist/renderer-smoke-artifacts/` and deletes its disposable profile
under `.dist/renderer-smoke-user-data/`. Run
`./packaging/smoke/run_electron_renderer_smoke.ps1` from the repository root for
the CI behavior, including the five-minute deadline, process checks and deletion
of both profile and output.

The installer accepts `/DATADIR` from [installer.nsh](installer.nsh). See
[work PC setup](../../docs/work-pc-setup.md) for its rules. To test an installer
without touching a real installation, build it with another `appId`,
`productName` and `extraMetadata.name`, then set `LOCALAPPDATA` to a disposable
folder when starting the app.

The package audit checks that both the shell and backend use the Windows GUI
subsystem. The same windowless backend executable runs each solver job.
The resource audit requires the frozen backend, project license, complete
direct/transitive third-party notices, a CycloneDX 1.6 SBOM, the locked Python
wheel license bundle, Python's license, and Electron's version-matched
`LICENSE.electron.txt` and `LICENSES.chromium.html`. Every SBOM license pointer
must resolve inside the unpacked application. The audit also rejects operational databases, private
instructor/pairing CSVs, jobs, logs, settings, generated data, tests, and source
control metadata from the backend resource tree.

## Continuous integration

`.github/workflows/windows-package.yml` runs the full
`packaging/electron/build_windows.ps1` pipeline on `windows-latest` when
manually dispatched or when a `v*.*.*` version tag is pushed. The packaged
renderer smoke must pass before the job uploads the unsigned NSIS installer
as a short-lived build artifact (1-day retention);
tagged runs then publish that installer, release notes, and checksums as a
GitHub release. Routine pushes and pull requests continue to use the regular
CI workflow without retaining the large Windows package outputs.

What the CI job proves:

- The frozen backend and Electron package build cleanly from a fresh checkout
  with pinned dependencies (`npm ci`, `requirements-packaging.txt`).
- Desktop unit tests, syntax checks, and the packaged-resource audit
  (`verify:package`) pass against the freshly built tree.
- The frozen `aqua-backend.exe` starts, serves `/api/ready`, and enforces
  launch-token auth with `PYTHONPATH`/`PYTHONHOME` unset and every
  Python-related directory stripped from the child `PATH` — so the executable
  demonstrably does not lean on the runner's system Python.
- Packaging-contract tests (`test_packaged_resources.py`,
  `test_third_party_notices.py`, `test_release_metadata.py`,
  `test_process_harness.py`, `test_packaged_smoke.py`) pass on Windows.
- The packaged Electron renderer passes the workflow described above within
  five minutes. CI verifies that the packaged processes exit, cleans up any
  survivors if the smoke fails or hangs, and deletes the temporary profile
  and synthetic outputs. It uploads only the installer.

What it does **not** prove (future work):

- It is not a true clean-machine test: the runner has Python, Node, and build
  tooling installed. Only the child-process PATH stripping approximates their
  absence for the frozen exe itself.
- The NSIS installer is built but never executed — install, shortcuts,
  uninstall, and upgrade flows are unverified in CI.
- The harness supplies picker and save responses, so interaction with the
  Windows dialog windows themselves remains unverified.
- No code signing: CI produces unsigned artifacts only, including the installer
  in a tagged GitHub release (see below). No signing secrets exist in the
  repository or workflow.

## Signing warning

Local builds and public releases are unsigned for now. Windows SmartScreen can
warn about or block an unsigned installer, and users cannot verify the
publisher. The [release posture](../../docs/decisions.md#release-posture)
allows this, provided the release notes say so. Put that warning in the
version's `CHANGELOG.md` section before tagging, because the release workflow
copies its notes from there.

[#82](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/82)
tracks signing the application executable and the NSIS installer in CI. Never
commit certificate files or signing secrets.
