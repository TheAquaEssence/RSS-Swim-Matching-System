# Desktop renderer

React is the sole desktop interface. The [design system](../docs/renderer-design-system.md),
[API guide](contracts.md), [maintenance guide](maintenance.md) and
[cutover record](../docs/renderer-cutover.md) describe its boundaries.
Comparison columns below refer to the retired interface.

## Build and verify

Use the [Windows setup](../docs/development.md#windows-contributor-setup)
and an active Python environment. From the repository root run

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

The smokes create temporary profiles and synthetic files. The design smoke
substitutes a local fixture bundle. The workflow smoke checks six scenarios,
including read-only recovery and saved CSV and PDF text. The test driver
uses pypdf from the development requirements. For an interactive check run

```powershell
$scratch = Join-Path ([IO.Path]::GetTempPath()) ("aqua-" + [guid]::NewGuid())
python start.py --data-dir $scratch
```

Expect **Import files**. No renderer selection is needed. If a build is
missing, close the app and rebuild before retrying. Never reset a data folder
to repair program files. If the heartbeat fails, the status bar warns and
retries the connection. Check saved state before repeating an edit.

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
| Assessments | Linked by swimmer ID. A name and birth date match is only offered | Same file rules. Open Tools → Assessments to edit, restore and remove |
| Failed reads | The exporter's grouped retry results. Nothing contacts Jackrabbit | A failed capture is now named separately from an adapted need |

Dated weekly plans remain readable under Tools → Prior results. Synthetic files cannot prove that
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

Report checks cover these cases.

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

## Launch and package boundaries

The authenticated host snapshots only `index.html`, `assets/renderer.js` and
`assets/renderer.css` from `renderer/dist/` at startup. Local fonts live in
`renderer/public/vendor/fonts/`. Keep the allowlist, Vite output names, PyInstaller
recipe and desktop verifier aligned. Vite emits third-party license text for
the installer separately. See [packaging](../packaging/electron/README.md)
and the [9J measurements](../docs/renderer-verification.md).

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
