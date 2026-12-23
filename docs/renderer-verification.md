# Step 9J source verification

[Issue 174](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/174)
remains open for Windows verification. The original renderer is still the default.
This record covers source Electron on Linux using synthetic inputs. It does
not authorize cutover, packaging, a live pilot or release.
For earlier evidence, see the [baseline workflow checks](../renderer/README.md#baseline-and-parity-checks)
and [API contract decisions](../renderer/contracts.md#generator-decision).

## Reproduce

Use the [development setup](development.md#windows-contributor-setup) with the
Python environment active. Run the [renderer commands](../renderer/README.md#try-it-and-return-to-the-original-app)
including the fixture build. To repeat just the comparison after building, run
`node desktop/tests/parity.smoke.cjs` at the repository root. It uses the
locked desktop Electron and Playwright Core. No browser server, installed
application or existing profile is needed. Linux needs a display and the
Electron system libraries.

The [comparison](../desktop/tests/parity.smoke.cjs) starts the actual desktop
host and Python worker, one renderer at a time. Each case gets a fresh temporary
profile. It copies the synthetic demo, activates one class on a copy of the
version 3 exporter example, and generates the other inputs in that profile.
The service seeds saved history. The single-slot case selects the copied files
through the authenticated file-selection API in both renderers. Bundle imports,
matching, changes and downloads use the UI. The test supplies the destination
to the save dialog and reads the files written by the desktop host. It closes
the app before reopening or deleting a profile. It compares booking membership,
decisions, warnings, locks, corrections, finalized state, CSV rows and PDF text
by page. Job identifiers, version values and PDF creation metadata vary by run.

## Synthetic operator walkthrough

1. Open Slot matching in the original or Import in the preview. Choose the
   same bundle and two-person pool. Use saved teaching history and confirm
   the shared start on Monday and Wednesday.
2. Select every non-overlapping slot. Try keeping both bookings with the same
   instructor. Reassign the second, check again and confirm the pool.
3. Start matching, stop after the active slot, then check and confirm the
   remaining selection. To exercise a real failure the test temporarily
   creates a directory at the pending Thursday slot's output file path.
   After the other slots finish, remove the obstruction and retry Thursday.
4. Review all results and filter to the shortages. Restore the full list.
   Correct the second member's birth date and preview the change. Check that
   only the affected slot becomes outdated. Match it again and verify Keep.
5. Finalize the eligible slots. Compare finalized and full management reports,
   then change the audience to one instructor. Close the app. Start without
   `--react-renderer` on that same disposable profile. Verify read-only results
   and re-download the finalized schedule. No database conversion or reset is
   needed. Restart loses unsaved edits and undo. Finalized slots stay protected.

## Verification matrix

| Check | Expected | Observed in source Electron |
| --- | --- | --- |
| Single-slot CSVs | Preserve four fixed bookings and six swimmers including both pairs. Respect baby, adult and adapted needs. | Both generated all four expected assignments with the copied history CSV. Headless API demo also passed. |
| History selection | Saved by default. A narrower selection uses one saved term. A file replaces saved history for this run. Omission gives no continuity. | The selected term and CSV each preserved the intended instructor. Omission produced no history facts. |
| Version 3 | Recognize the enrolled class and the exporter's unresolved retry evidence. | Both reported one complete retry pass with three unresolved records. Confirming the shared start retained both weekdays and the existing instructor. |
| Version 2 | Keep the fixed pair and reassign its competitor. Reject simultaneous use of one instructor. | Both reported two blocked Keeps. After changing one choice the two bookings had different instructors. |
| Overlap and interruption | Leave the staggered start unmatched, keep completed results and recheck waiting slots. | The preview disabled the overlapping selection. The original refused the overlap at the service. Both retained the completed slot across pause. |
| Failed slot | Retain the other four results. Retry only the failed slot after a new pool confirmation. | Four slots were exported at failure, five after retry. The retained results were unchanged. |
| Large review | Keep shortages separate from pending work. Initially render at most 20 bookings. | 105 bookings were matched or reviewed, 98 were unassigned and one more was pending. The original paged through 20 at a time. The preview showed 20 then the remaining 85 on request. |
| Correction | Change the second member only. Mark the slot outdated immediately and keep the valid lock after regeneration. | One outdated slot. Regeneration cleared the stale state. The corrected age was 9 in the finalized CSV and the original instructor remained locked. |
| Whole-slot finalization | The still-open shortage and unprocessed slot must stay outside the finalized set. | Four finalized slots, five bookings, six swimmers. Finalization changed no booking decisions. |
| Management | Reconcile the source, review and actual files. Preserve leading zeroes and exclude private notes. | Assignment and analysis each included 106 bookings. Seven assigned, 98 unassigned, one pending. The open-work report contained 99 rows with reasons and next steps. No note marker in either format. |
| Individual | Include only valid assignments for one instructor. Omit IDs, other instructors, open work, locks and scores. | Member names and totals agreed with the reviewed assignments. The CSV header and PDF text passed the audience checks, subject to the Unicode limitation below. |
| Restart and rollback | The original reopens the same profile for reading after either renderer. | Both restarts preserved the decisions and finalized flags. No change buttons were available. A new finalized CSV and PDF agreed with the pre-restart report. |
| Widths and themes | No page-wide horizontal scroll at 980×768, 1366×768 or 1440×900. Check smaller logical viewports as well. | Both themes passed the three widths at launch and in Review. The preview also fit 1093×614, 911×512, 781×439 and 683×384. The original needed 980 pixels at the three narrowest sizes. |
| Keyboard and semantics | Reach actions, navigate bookings and recover focus. Expose headings, named controls and a live status. | Keyboard-only traversal covered matching through review after staging the four files. Both accessibility trees exposed the expected roles in Review. Keyboard operation covered filtering and paging or expansion. The preview returned focus to the selected row after Escape. |

The width checks measure the document at launch and in Review. The four
smaller viewports approximate 125%, 150%, 175% and 200% scaling of a
1366×768 screen by reducing the available CSS pixels. This leaves the OS
scale unchanged. The original accessibility smoke exercised 30 actions per
theme. Its lowest sampled text contrast was 4.62 in dark mode and 5.38 in
light mode. The preview design fixture and maintenance workflows recorded
minimum sampled ratios of 5.32 and 5.42 respectively. These spot checks
cannot establish accessibility conformance.

## Defects and differences

- The old weekly smoke entered an age into the default date-of-birth field.
  No valid correction was offered and waiting for **Apply changes** timed out.
  The test now selects **Age** and checks both occurrences are eligible before
  applying. Lock, cancel, undo, regeneration, finalization, explicit history
  saving and the day-scoped PDF are still required.
- The original UI resubmitted a completed slot when checking the selection
  after a pause. The service correctly rejected it with HTTP 409. Rebuilding
  from the waiting slots preserves the completed work and each saved choice.
- The preview could not confirm the demo pool. The readiness response identified
  the file as synthetic but returned zero IDs. It now lists the available IDs
  and retains the demo status. The existing mixed-source restriction and the
  separation from saved instructor profiles still apply.
- The original starts in Matching. The preview starts in Import, asks about
  every existing assignment and defaults reports to finalized slots once
  available. The original uses a slot default and starts with the entire
  import. The comparison sets equivalent scopes before inspecting files.
  The dated pilot remains in the original app.
- **Mixed-script names.** Both renderers use the shared PDF writer. It embeds
  a subset of Noto Sans SC for mixed-script lines. The saved CSV and extracted
  PDF must preserve the full synthetic name `Zoë 李`. This verifies the tested
  characters only. Inspect printed glyphs in the target Windows viewer.
  The regular font was generated with FontTools 4.69.1 using
  `fonttools varLib.instancer NotoSansSC[wght].ttf wght=400 --update-name-table --output NotoSansSC-Regular.ttf`
  from [Google Fonts](https://github.com/google/fonts/tree/main/ofl/notosanssc)
  (input SHA-256 `a3041811a78c361b1de50f953c805e0244951c21c5bd412f7232ef0d899af0da`).
  Its OFL accompanies the static font.

## Source measurements

| Measurement | Original | Preview |
| --- | --- | --- |
| Six fresh starts, median and range in ms | 2,018 (1,762–2,611) | 1,973 (1,855–2,154) |
| Electron working set, median and range in KiB | 580,714 (560,948–583,908) | 534,812 (533,672–537,872) |
| Decoded resources at readiness, bytes | 447,925 | 827,414 |
| Unassigned filter, three repetitions in ms | 79, 70, 72 | 58, 49, 44 |
| Reopen in original renderer after using this renderer, ms | 1,765 | 998 |

Each cold application start uses a new Electron process, Python service and
empty profile. The timer starts immediately before Playwright launches
Electron and stops at **Host: online** or the preview's ready footer.
The landing screens do different work. The OS file cache stays warm between
trials. The two restarts open existing profiles and are counted separately.

At that point the test sums the Electron processes' working sets. Shared
pages can count more than once and the Python service is excluded. Resource
bytes sum the decoded script, link and CSS-initiated responses, including
fonts. The preview build on disk totals 779,560 bytes across the HTML
(514), CSS (36,747) and JavaScript (742,299).

The large-list measurement starts at the Enter key on **Unassigned** in
Review with 105 results. It ends two animation frames after the view shows
98 filtered records. The test restores the full list before each repetition.
These timings include Playwright overhead.

## Repeating the original browser checks

Use the development requirements, the desktop install and Edge on Windows.
On Linux use the Chromium headless shell for the locked Playwright version.
The [runner](../scripts/legacy_browser.py) starts an isolated service on a
loopback socket. It supplies the existing synthetic roster for the two checks
that require it. Run from the root, one command at a time.

```sh
python scripts/legacy_browser.py weekly
python scripts/legacy_browser.py review
python scripts/legacy_browser.py accessibility
python scripts/legacy_browser.py jackrabbit-evidence
python scripts/legacy_browser.py run-lifecycle
python scripts/legacy_browser.py swimmer-editor
```

## Environment and checks

Linux source checkout based on `a656fe7`, 23 December 2026. Python 3.14.10,
OR-Tools 9.15.6755, Node 26.15.0, npm 11.21.3, Electron 43.8.1,
Playwright Core 1.61.1 and Chromium headless shell 149.0.7827.55. CI uses
Node 24 on Windows. This local run supplies no Windows CI result.

| Check | Result |
| --- | --- |
| Serial `python -m pytest -q -rs` | 2,062 passed, two packaged smoke skips (missing frozen backend and GUI opt-in). One Starlette TestClient deprecation warning. The additional demo regression was added after collection. Both pool and source readiness suites then passed all 33 cases. |
| Ruff, mypy, attribution and desktop syntax | Passed. Mypy checked 114 files with the existing exclusions. |
| Desktop unit tests | 63 passed, five existing Linux failures. Four in `backend-process.test.cjs` concern Windows command and path resolution and one in `download_bridge.test.cjs` concerns the Windows default save path. |
| Locked installs | Renderer and desktop completed. npm reported four moderate and six high findings on desktop, zero on the renderer. No dependency changes. |
| API drift, TypeScript, build and fixture build | Passed. Vite deferred both local font URLs to runtime and warned about the production JS chunk size. Inter loaded in both applications. |
| Vitest and Testing Library | 138 passed in 12 files with `npm --prefix renderer test -- --maxWorkers=2`. |
| Source Electron | Seven passed, covering launch and rollback, design fixture, maintenance, import, matching, review and finalization. The launch smoke recorded 1,848 ms for the original, 1,808 ms for the preview and 1,749 ms for return to the original. |
| Original browser workflows | Six passed in Chromium, covering weekly matching, review, accessibility, version 3 evidence, run lifecycle and the swimmer editor. |
| Paired walkthrough | Six comparisons passed across 12 fresh profiles and two original-renderer restarts. Each renderer wrote five CSV and PDF pairs. Each restart wrote another finalized pair. |

## Remaining Windows checks

Repeat the synthetic walkthrough on Windows with the production display
settings, keyboard alone and a screen reader. Check names and state changes
in the confirmation dialogs, progress and recovery announcements, focus after
closing details, and the report audience. At each OS scale from 100% to 200%
in 25-point increments, inspect Inter and fallback glyphs, clipping, focus
visibility, forced colors and native open and save dialogs. Check the PDF
in a Windows viewer against the UTF-8 CSV. On Linux the native file bridge
rejects POSIX source paths, so only the refusal was verified there.

Agree on performance tolerances before sign-off. The Windows package workflow checks the
frozen backend and same-profile rollback in the unpacked build. Verify the
installer, installed footprint and rollback again on a managed workstation. The preview still requires an explicit switch.
