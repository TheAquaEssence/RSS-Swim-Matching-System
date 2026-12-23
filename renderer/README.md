# Matching preview

[Step 9A](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/165)
adds an opt-in preview for the [parallel migration](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/136).
[Step 9B](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/166)
adds its four-step shell and shared components. See the
[design system](../docs/renderer-design-system.md) to add views.
[Step 9I](maintenance.md) connects maintenance, explanations and prior results under
**Tools**. The original renderer remains the default and owns all booking workflows.
The preview has no matching, booking import or review actions yet. Its maintenance
views save through the same local service as the original. In the browser it stores only
the theme and the optional operator name, under the keys the original already uses.

## Try it and return to the original app

Follow [Windows contributor setup](../docs/development.md#windows-contributor-setup)
including the desktop install. With the Python environment active, run these
commands from the repository root in PowerShell. Use synthetic data only.

```powershell
npm --prefix renderer ci --ignore-scripts
npm --prefix renderer run typecheck
npm --prefix renderer test
npm --prefix renderer run build
npm --prefix renderer run build:fixture
node desktop/tests/renderer-launch.smoke.cjs
node desktop/tests/renderer-design.smoke.cjs
node desktop/tests/renderer-maintenance.smoke.cjs
```

The [source smoke](../desktop/tests/renderer-launch.smoke.cjs) creates and
removes one temporary profile. It waits for the original app, the preview
and the original app again, closing each process before the next. It checks
the sandbox, preload, authentication, asset origin, keyboard focus and return
instructions. The Windows CI renderer job runs this sequence without Vite
serving requests. CI does not yet run the
[design smoke](../desktop/tests/renderer-design.smoke.cjs). Give it a folder
argument to save screenshots. Its [synthetic fixture](fixture/main.tsx) builds
into `.dist/` and is never part of the preview build. The
[maintenance smoke](maintenance.md#checks) also runs locally only.

For a manual check in a fresh PowerShell session, keep the same scratch
folder for both commands. Close the window and wait for the first command
to return before starting the second.

```powershell
$env:AQUA_USER_DATA = Join-Path ([IO.Path]::GetTempPath()) ("aqua-" + [guid]::NewGuid())
npm --prefix desktop start -- --react-renderer
npm --prefix desktop start
```

Expect **Import** with no connection message. Select **Show how to return** to
read the restart instructions. The second launch opens the usual Matching
view. Close this PowerShell session afterwards. Never copy or reset storage
to change renderers. Finish or discard unsaved work before quitting.
An existing instance keeps the Electron profile lock through shutdown.
Do not point an independent browser development backend at its data folder.

## What can fail

- A missing, empty or linked build file stops preview startup before readiness.
  Dismiss the error and relaunch without the switch. To repair the preview,
  close the app, rebuild all assets and try again. Legacy startup needs no build.
- A backend or window startup error ends the launch through the bounded
  shutdown path. There is no automatic second launch. If JavaScript cannot load,
  the HTML includes instructions for returning to the original app.
- A missing or malformed heartbeat response shows a warning in the status bar.
  The preview retries after ten seconds and cancels pending work on unmount.
  If the service exited, quit and relaunch. This check never retries an edit.

## Launch and package boundaries

[Electron](../desktop/main.cjs) passes the one-launch choice through
[the backend controller](../desktop/backend-process.cjs) as
`AQUA_RENDERER=react` or `legacy`. The switch takes effect only at startup.
[FastAPI](../backend/server.py) requires desktop authentication for the preview.
It reads the complete build into memory once and serves it at the normal
loopback origin, with the existing CSP, host validation and cache policy.
Only the two health probes bypass launch authentication. Neither URLs nor
renderer code contain the capability. No dev server, remote fonts, runtime
style injection or additional preload methods are needed.

The [PyInstaller recipe](../packaging/pyinstaller/aqua-backend.spec) collects
`frontend/`, including the dashboard. [Electron Builder](../desktop/package.json)
carries the frozen backend as a resource. For packaging integration, run
the locked renderer install and build before freezing, keep the existing
tree and add only these files under the resolved resource root.

- `renderer/dist/index.html`
- `renderer/dist/assets/renderer.js`
- `renderer/dist/assets/renderer.css`

Keep the fixed names and host allowlist in sync when adding chunks or fonts.
Exclude dependency trees, source, tests and private files. Include the MIT
notices from `react`, `react-dom` and `scheduler`, and the MIT and 0BSD notices
from the Radix graph below, in distribution metadata.
The [packaged smoke](../packaging/electron/README.md#packaged-renderer-smoke)
covers legacy workflows. Verify the opt-in and rollback separately on Windows
before any cutover. This source change does not build an installer.

## Dependencies and measurements

The independent [lockfile](package-lock.json) pins the full graph. No changes
to desktop or Python dependencies are needed. Node 24 matches desktop CI.
Vite transforms TSX directly. CSS Modules emit a separate stylesheet.

| Packages | License | Purpose |
| --- | --- | --- |
| react and react-dom 19.3.1, scheduler 0.28.0 (transitive) | MIT | Strict Mode and browser rendering |
| @radix-ui/react-dropdown-menu 2.3.1, @radix-ui/react-tooltip 1.5.1 | MIT | Menu and tooltip positioning, focus and dismissal |
| 36 transitive packages of those two, including @floating-ui/dom 1.8.1 and react-remove-scroll 2.7.2 | MIT, tslib 2.9.1 0BSD | Pinned in the lockfile. The menu is not modal, so the scroll lock never injects its style element |
| typescript 7.1.2 | Apache-2.0 | Strict checks including optional properties and indexed access |
| @types/react 19.3.4, @types/react-dom 19.3.0, @types/node 24.19.5 | MIT | React, tooling and test types |
| vite 8.4.5, vitest 5.1.2 | MIT | One build and test transform configuration |
| @testing-library/react 16.3.3, @testing-library/dom 10.4.2, jsdom 31.3.0 | MIT | DOM behavior and cleanup without Electron |

Source observations on Linux with Python 3.14.10, Node 24.24.0, npm 11.21.3
and Electron 43.8.1, using the synthetic smoke above on 23 December 2026.

- Two builds after a clean locked install produced byte-identical HTML (514
  bytes), JS (333,047) and CSS (11,261), 344,822 bytes before packaging. Step 9A
  was 221,099. These builds used Node 26.15.0. React, Radix and all shared components are in one file. The baseline frontend tree at `9b019d9` contains
  851,503 bytes across 42 tracked files excluding tests and Python.
- One sequential Step 9A trial measured 3,625 ms to the first legacy online status,
  2,470 ms to the preview connection and 2,949 ms to legacy after rollback.
  Each interval starts before Playwright launches source Electron. The views
  do different work and later launches can use warm caches. These timings
  establish no performance threshold. Windows startup, scaling, unpacked
  package and installer sizes remain unmeasured here.

## Baseline and parity checks

All three baseline issues were open at review. Synthetic evidence at
`9b019d9` includes report reconciliation ([#135](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/135),
`1e8f35e`), flow and rollback ([#137](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/137),
`6afb402`) and the integrated handoff ([#153](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/153),
`b43d66c`). Recheck with the [disposable test setup](../docs/agents/checks.md).

```powershell
python -m pytest -q -rs backend/tests/test_review_reports.py backend/tests/test_integrated_handoff.py backend/tests/test_slot_optimizer_cutover.py solvers/python_cpsat/engine/tests/test_slot_flow.py
python -m pytest -q -rs backend/tests/test_renderer_launch.py backend/tests/test_launch_auth.py backend/tests/test_host_security.py backend/tests/test_security_headers.py
npm --prefix desktop run check
npm --prefix desktop test
```

Use the following checks when each workflow moves. JavaScript tests are in
[desktop/tests](../desktop/tests/) and Python tests in [backend/tests](../backend/tests/).
The standalone smoke scripts need isolated synthetic inputs. The preview
does not establish end-to-end parity or live source completeness.

| Current entry | Behavior to retain | Reference checks |
| --- | --- | --- |
| `/`, `#matchingView` | Single-slot files, bundle import, Keep/Reassign, errors and cancellation | `generate_flow.test.cjs`, `jackrabbit-evidence.smoke.cjs`, `test_run_lifecycle.py` |
| `#weeklyView` | Confirm one pool, select and retry independent slots, protect retained work | `weekly.smoke.cjs`, `test_weekly_workspace.py`, `test_slot_selection.py` |
| `#results-section`, booking review | Inspect evidence, change assignments, lock, undo, handle stale results | `review.smoke.cjs`, `test_review_actions.py`, `profile_drawer.test.cjs` |
| Reports and downloads from review | Reconcile scope, audience, identifiers and unresolved bookings across CSV and PDF | `test_review_reports.py`, `download_bridge.test.cjs`, packaged smoke |
| Startup recovery and prior results | Restore valid read-only artifacts, handle unavailable files | `run-lifecycle.smoke.cjs`, `test_result_recovery.py` |
| `#advancedSection`, `#settings-history` | File choices, term selection, history update and undo | `test_session_selection_settings.py`, `test_history_updates.py` |
| `#settings-reference`, `#settings-instructors` | Edit rankings, saved profiles and supplied instructor files | `reference_editors.test.cjs`, `instructor_file_editor.test.cjs`, `test_rankings_editor.py` |
| Swimmer editor and assessments | Keep corrections scoped and revalidate eligibility | `swimmer-editor.smoke.cjs`, `test_assessments.py`, `test_eligibility_review.py` |
| `/xai/` and `/xai/static/` | Local explanation dashboard, what-if and return navigation | `xai_dashboard.test.cjs`, `test_xai_router.py`, `test_xai_functional.py` |
| All views and native file selection | Keyboard, focus, local assets and validated IPC | `accessibility.smoke.cjs`, `dialog_bridge.test.cjs`, `preload.test.cjs`, `main.test.cjs` |
