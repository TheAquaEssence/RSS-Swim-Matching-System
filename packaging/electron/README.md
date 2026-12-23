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

The script restores and builds the renderer first. PyInstaller collects the
three runtime assets, fonts and local API. The script then installs desktop
dependencies, runs checks, builds the unpacked application and NSIS installer,
and verifies the packaged bytes and notices. Use `-SkipInstall` only with both
locked installs present. A reused backend (`-SkipBackend`) must contain exactly
the same renderer build.

Expected outputs:

- `.dist/electron/win-unpacked/Aqua Essence.exe`
- `.dist/electron/Aqua-Essence-Setup-<version>-<arch>.exe`

## Packaged renderer smoke

Install `requirements-dev.txt` in the test driver environment for PDF
extraction. The application itself includes its own Python runtime.
From the repository root run

```powershell
./packaging/smoke/run_electron_renderer_smoke.ps1
```

The script enforces an eleven-minute deadline, checks process cleanup and
deletes the temporary folder. For just the Playwright scenarios, use
`npm --prefix desktop run smoke:renderer`. Both run the unpacked executable.
The workflow covers authenticated startup, real styles and fonts, Keep and
Reassign, pause and retry, correction, finalization, mixed-script exports,
read-only restart, keyboard matching, instructor import, explanations,
file selection and profile relocation. Only native dialog responses are
scripted. Verify the installer and real dialogs separately on a work PC.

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
  eleven minutes. CI verifies that the packaged processes exit, cleans up any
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
