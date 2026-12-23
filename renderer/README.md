# Matching preview

[Step 9A](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/165)
adds an opt-in preview for the [parallel migration](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/136).
[Step 9B](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/166)
adds its four-step shell and shared components. See the
[design system](../docs/renderer-design-system.md) to add views.
[Step 9D](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/168)
connects [Import](#guided-import).
[Step 9E](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/169)
connects [Select slots](#select-slots).
[Step 9F](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/170)
explains results in [Review](#review).
[Step 9G](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/171)
adds [corrections, locks, undo and matching again](#change-results).
[Step 9H](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/172)
finishes the workflow with [Finalize & export](#finalize-and-export).
React is now the default. See [cutover evidence](../docs/renderer-cutover.md). The preview stores
only the theme choice, never operator or booking data. Imports, saved history,
profiles and assessments use the same local service and storage as the original.
[Step 9I](maintenance.md) connects maintenance, explanations and prior results under Tools.
[Step 9J](../docs/renderer-verification.md) compares both renderers and records
the remaining Windows checks.

## Try it and return to the original app

Follow [Windows contributor setup](../docs/development.md#windows-contributor-setup)
including the desktop install. With the Python environment active, run these
commands from the repository root in PowerShell. Use synthetic data only.

```powershell
npm --prefix renderer ci --ignore-scripts
npm --prefix renderer run api:check
npm --prefix renderer run typecheck
npm --prefix renderer test -- --maxWorkers=2
npm --prefix renderer run build
npm --prefix renderer run build:fixture
node desktop/tests/renderer-launch.smoke.cjs
node desktop/tests/renderer-design.smoke.cjs
node desktop/tests/renderer-maintenance.smoke.cjs
node desktop/tests/renderer-import.smoke.cjs
node desktop/tests/renderer-matching.smoke.cjs
node desktop/tests/renderer-review.smoke.cjs
node desktop/tests/renderer-finalize.smoke.cjs
node desktop/tests/parity.smoke.cjs
```

The [source smoke](../desktop/tests/renderer-launch.smoke.cjs) creates and
removes one temporary profile. It waits for the original app, the preview
and the original app again, closing each process before the next. It checks
the sandbox, preload, authentication, asset origin, keyboard focus and return
instructions. The Windows CI renderer job runs the seven source smokes
above and the [paired walkthrough](../docs/renderer-verification.md) without a
development server. The design smoke substitutes a [synthetic fixture](fixture/main.tsx)
built into `.dist/`. The paired walkthrough uses both application builds.
Run without arguments to remove the temporary profiles and reports afterwards.
For local inspection of synthetic inputs, the design, maintenance, import,
matching, review and finalize smokes accept a screenshot directory. The
finalize smoke also saves its CSV and PDF reports there.

For a manual check in a fresh PowerShell session, keep the same scratch
folder for both commands. Close the window and wait for the first command
to return before starting the second.

```powershell
$env:AQUA_USER_DATA = Join-Path ([IO.Path]::GetTempPath()) ("aqua-" + [guid]::NewGuid())
npm --prefix desktop start
npm --prefix desktop start -- --legacy-renderer
```

Expect **Import files** with no connection message. Open **Tools** and choose
**Return to the original app** to read the restart instructions. The second launch opens the usual Matching
view. Close this PowerShell session afterwards. Never copy or reset storage
to change renderers. Finish or discard unsaved work before quitting.
An existing instance keeps the Electron profile lock through shutdown.
Do not point an independent browser development backend at its data folder.

## What can fail

- A missing, empty or linked build file stops preview startup before readiness.
  Dismiss the error and relaunch with `--legacy-renderer`. To repair the preview,
  close the app, rebuild all assets and try again. Legacy startup needs no build.
- A backend or window startup error ends the launch through the bounded
  shutdown path. There is no automatic second launch. If JavaScript cannot load,
  the HTML includes instructions for returning to the original app.
- A missing or malformed heartbeat response shows a warning in the status bar.
  The preview retries after ten seconds and cancels pending work on unmount.
  If the service exited, quit and relaunch. This check never retries an edit.

## Guided import

[MatchingApp](src/MatchingApp.tsx) composes the matching steps and
[src/import](src/import/) holds this one. Pass maintenance views through its
`tools` prop and later steps through `steps`.

| Task | Behavior | Compared with the original |
| --- | --- | --- |
| Check a bundle | One bundle and one instructor pool. Counts place each booking with swimmers in usable, held or excluded | Same preview route. The original has no single count |
| Separate files | Native dialog, optional evidence file, or fill all from one bundle | Same selection and readiness rules |
| Teaching history | Saved history by default. A file covers one run. Corrections apply to one run. Saving compares values first and has its own confirmation | Same rules, now on one page |
| Profiles | Disputed permissions count as No until chosen. Saving file values is separate | Same rules |
| Assessments | Linked by swimmer ID. A name and birth date match is only offered | Same file rules. Edit, restore and remove stay in the original |
| Failed reads | The exporter's grouped retry results. Nothing contacts Jackrabbit | A failed capture is now named separately from an adapted need |

Dated weekly plans stay in the original app. Synthetic files cannot prove that
a real export is complete or that anyone attended.

### Recover from a failure

- A rejected file keeps the last checked import. Choose **Keep checked files** to
  continue with it and its answers.
- After a lost reply for separate files, the page reads the selection again and
  shows what the service holds.
- An answer refused as outdated keeps its dialog. Choose **Reload import**, then
  answer again. Nothing is sent twice.
- A reload keeps the checked import. File choices and unapplied changes are lost
  and the status bar says so.
- If assessments save but the open import cannot use them, choose **Check import
  again**.

### Roll back

Close the preview and start with `--legacy-renderer`. The original app opens
the same import. Undo a profile save in Manage Instructors and restore earlier
assessments from their versions. A saved history update has no undo in either
app. Import a corrected file and choose its values. The slice adds response
fields only and no migration. Reverting its commits is enough to remove it.

## Select slots

[src/slots](src/slots/) selects, checks and matches. Every rule stays in the
local service, which checks overlap, Keep choices and the pool again.

| Task | Behavior | Compared with the original |
| --- | --- | --- |
| Select | Slots by term, day and dates. Recurring weekdays form one group. A slot that shares lesson time with a selected or completed slot cannot be selected and names the other | Same overlap rule |
| Existing assignments | Each slot asks Keep or Reassign with nothing chosen, and each booking can differ | The original starts from the import's choice |
| Check and confirm | **Check selection** shows what cannot be kept. The instructors are then confirmed for that check only | Same routes and revision |
| Progress | In the status bar on every page, with **Stop after this slot**. It returns after a reload | Same stop between slots |
| Results | Assigned, short of staff, held, outdated, failed, waiting and not started are separate | Same facts |
| Separate files | One slot. The service lists its assignments when matching is first asked for | Each booking can now have its own choice |

Changing the selection, an answer, a file, history, a profile, an assessment or
any other saved data removes the confirmation.

### Recover from a failed or stopped run

- **A slot failed.** Other results stay. Choose **Select 1 failed slot**, then check
  and confirm again. A shortage is a result, so it is not offered for a retry.
- **The run was stopped.** Slots that did not start stay selected. Check and
  confirm them again, or choose **Clear selection** or **Review results** to
  leave them unmatched.
- **The reply was lost.** The page reads the current state and never sends the
  request again. For separate files choose **Check for a result**.
- **Inputs changed.** Choose **Check the files again**. After a restart, choose the
  files again first.
- **The service is busy.** It accepts one run every five seconds. The confirmed
  selection stays ready.
- **Stop waiting** for separate files only stops the page. The service can still finish.

### Roll back slot matching

Close the preview and start with `--legacy-renderer`. The original app opens
the same import and its completed slots. There is no migration. Reverting the
slice also removes the per-booking choice from `generate` and the release of
checked slots, which the original app does not use.

## Review

[src/review](src/review/) lists the results and explains each booking. Reading
changes nothing. Eligibility, scores, reasons and history states come from the local
service, and the page never works them out again.

| Task | Behavior | Compared with the original |
| --- | --- | --- |
| Coverage | Bookings and swimmers assigned, and assessed swimmers out of those assigned, for all slots or one. Compatibility is weighted by assessed swimmers, so a private 70 and a pair at 80 give 76.7%. Nobody assessed shows **Insufficient information**, and a measured zero shows 0% | Same slot averages. The original shows them for each slot |
| Find a booking | All, needs attention and unassigned counts follow the slot, search, instructor, type and lock. Search text and IDs stay out of the address | Same facts, now in one list |
| Shortage | **Nobody qualified** and **Nobody free** are separate. Each competing booking opens from the list, and **Back to** restores the filters, scroll and link | The original links competing bookings by ID |
| Warnings | A row shows up to three. Details show every one for both swimmers, including acknowledged ones | Same issues and levels |
| Teaching history | Confirmed, disputed, not verified, no current instructor or none, for each swimmer, with term, lessons, dates, cover and what staff left out | The original shows only the instructor and counts used for matching |
| Profiles | Name, birth date, age at the first lesson, needed qualifications and personality. Care notes are never sent to the page | The original drawer also shows care notes |

A clear explanation does not prove that the solver chose correctly. Compare it
with the job's own evidence and reports.

### Recover from missing details

- **Names or history cannot load.** Results stay listed by ID with their scores and
  reasons. Choose **Load details again**. If the inputs changed, check the files again.
- **A slot is outdated.** Its scores leave the average until it is matched again.
- **Selected slots are not matched yet.** Reading still works. Go back to Select
  slots, or choose **Leave slots unmatched** to finish.
- **After a restart** the last results open for reading only.

### Roll back review

Close the preview and start with `--legacy-renderer`. The original app opens
the same results. The slice adds one read route and no stored data, so
reverting its commits is enough to remove it.

## Change results

[ReviewChanges](src/review/ReviewChanges.tsx) adds the changes to Review. The
local service checks and previews each one, and applies only that preview. No
matching rule changed.

| Task | Behavior | Compared with the original |
| --- | --- | --- |
| Correct a detail | Birth date in the native date field, age, adapted needs, personality or teaching history, in one slot, the selected bookings, all matched slots or the whole import, or only where it is missing. An unknown date starts empty and is never worked out from an age | Same rules. The preview now lists both swimmers of each affected booking with the age and qualifications on that slot's own dates |
| Outdated slots | The swimmer's slots are marked at once and leave the average. Nothing is matched until asked | Same rule |
| Match again | Whole slots, each once, in one preview with gains, losses and new, reopened or resolved warnings. Locks stay. A lock whose instructor no longer qualifies is named before it is removed | Same solver and locks |
| Change instructor | Lists who can teach the booking and why others cannot. The choice is locked | The original lists only the instructors it can offer, without reasons |
| Lock and unlock | Each lock shows whether it was kept, chosen or added by staff. Locking applies at once. Unlocking first shows what matching again would do | Same rules. The original also previews a single lock |
| Acknowledge | One warning at once, or one kind for the selected bookings. If its facts change it opens again. Others stay acknowledged | Same rule. The original also previews a single acknowledgement |
| Selected bookings | Lock, confirm, unlock or acknowledge. The preview lists each booking that will not change and why | Same eligibility |
| Undo | The whole last change in one step, after a preview that lists the restored details | Same rule. The preview in the original now lists these details too |

Finalized slots show no change controls, and a shared correction or undo leaves
them alone. An outdated slot accepts only corrections and matching again. While
slots are being matched or wait to be matched, nothing can change.

### Recover from a failed change

- **The results changed elsewhere.** The service refuses the change. Entered values
  stay. Choose **Reload results** and preview again.
- **The reply was lost.** The page reads the saved results and never sends the change
  again. It says whether anything changed.
- **The change could not be saved.** Nothing changes, in any slot. Preview it again.
- **The inputs changed.** Check the files again before another change.
- **The service is busy.** It matches once every five seconds. Wait, then preview again.
- **After a restart** undo is not available. The last results open for reading only.

### Roll back changes to results

Choose **Undo last change…** for an applied change that is not finalized. To
leave the preview, close it and start with `--legacy-renderer`. That restarts
the service, so undo what you do not want first. The original app opens the same
results for reading. Import the files again to change them there. The slice adds one read route and response fields, and no stored data
or migration. Reverting its commits is enough to remove it.

## Finalize and export

[FinalizeStep](src/finish/FinalizeStep.tsx) is the last step. Locking, acknowledging,
confirming, finalizing and downloading stay five separate actions. None of them
implies another.

| Task | Behavior | Compared with the original |
| --- | --- | --- |
| Confirm many bookings | **Bulk actions** in Review names its scope: selected, listed now, all that match the filters, days or slots, or all matched bookings. For 24 bookings with three open reviews and one unassigned, the preview says that 20 will be locked, 3 stay under review and 1 is unassigned | Same eligibility. The original has fewer scopes and one combined count |
| See what is open | Work is grouped as Resolve, Acknowledge and Optional. Each line opens its booking in Review and **Back to Finalize & export** returns | The original has no list |
| Finalize | Whole slots only. Ready slots are ticked at first. The preview lists the slots to finalize, the others with reasons, and the service checks the combined result again before anything is saved | Same rule and routes |
| Finalized slots | Keep every assignment and offer no change. Other slots stay open | Same rule |
| Preview a report | Shows the rows of the file itself, with counts and Draft, Finalized or Finalized, incomplete | The original shows a booking count |
| Choose what a report holds | Whole import, days or slots, or bookings chosen in Review, with **Finalized slots only** switched on once any slot is finalized | Same scopes. The original starts with every slot |
| Audience | Management, with record IDs and open bookings, or one instructor, with only their eligible bookings and no IDs, scores or open work | Same rule |
| Save | The desktop save dialog. The suggested name gives audience, report and state, never a person | Same dialog. The original names are fixed |

These report corrections also apply to files from the original app.

- A swimmer known only by birth date now has the age that Review shows, on the
  first lesson. These files said that the age was unknown.
- Headings repeat on each PDF page, a booking is not split across pages, and every
  page says whether the report is a draft.
- An individual schedule names its instructor. It no longer says that the slot has
  open bookings, or lists a booking that the instructor can no longer teach.

### Recover from a failed finalize or download

- **The results changed.** Nothing is finalized. Choose **Reload results** and preview again.
- **The reply was lost.** The saved results are read back. The request is never repeated.
- **A slot stays open.** The preview names its bookings. Answer them in Review, then finalize that slot on its own.
- **Chosen bookings no longer apply.** Any change to the results ends that choice. The
  report never widens to the whole import. Choose them again in Review.
- **The report did not load.** Choose **Load report again**. The choices stay.
- **The save was cancelled or failed.** Nothing is written. Download again. The page cannot
  tell whether a file was saved, so it never says so.
- **After a restart** the last results open for reading. Reports still download. Import
  the files again to finalize more slots.

### Roll back finalize and export

A finalized slot cannot be reopened in either renderer. Match its bookings in a
new import instead. To leave the preview, close it and start without
`--legacy-renderer`. The original app downloads the same reports. The slice adds one
read route, and no stored data or migration. Reverting its commits is enough to
remove it, and restores the earlier PDF layout and ages.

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

See [Step 9J source verification](../docs/renderer-verification.md) for the
current build and launch measurements. Earlier observations on Linux used
Python 3.14.10, Node 24.24.0, npm 11.21.3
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
