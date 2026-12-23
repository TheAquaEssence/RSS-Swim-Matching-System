# Desktop renderer cutover

On 23 December 2026 the owner approved the default change and separately
authorized retirement after a clean rollback rehearsal under [#175](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/175).
Neither decision authorizes a merge or release.

## Evidence before switching

The [migration review](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/50)
identified duplicate editor, report and explanation behavior. The shared
React and TypeScript workspace uses the existing Electron isolation, local
FastAPI contracts, worker, SQLite database and data location. Matching rules
and migrations are unchanged. See the [9J measurements](renderer-verification.md)
for startup, resources, keyboard checks, differences and manual checks still due.

- [CI on df57501](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/actions/runs/51447238085)
  passed 2,065 Python tests and 139 renderer tests. Six synthetic comparisons
  covered imports, matching and recovery, including finalized reports.
  Windows path casing, path aliases, stale downloads and asynchronous focus
  assertions were corrected before sign-off.
- [Windows package](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/actions/runs/51447525398)
  verified the frozen host, authenticated React startup, clean restart into the
  original interface, native bridge with scripted dialog responses, and exports.
  The shared writer now embeds Noto Sans SC for mixed-script lines. The saved
  CSV and text extracted from the PDF both preserved the complete test name.
- Real workstation installation, native dialog interaction, assistive technology,
  display scaling and print appearance still require manual verification.

## Reversible default

In the switch commit, start normally for React. To rehearse rollback, close
the application completely, then start the same executable with
`--legacy-renderer` using the same data folder. Do not reset storage or run
two writers. Confirm recovered records are read-only and compare finalized
members, decisions and exports before continuing. Stop on any safety,
privacy or recovery discrepancy.

The stage-one rehearsal started the original interface, the React default
and the original interface again with one synthetic profile. The paired
database walkthrough restarted into the original interface after React
finalization. Recovered decisions, corrections, locks, finalization flags,
CSV rows and PDF text matched. Separate source smokes exercised recovery
after moving the profile, native bridge hooks and final downloads after restart.
No live profile or workstation installation was used.

## After retirement

The rollback rehearsal belongs to commit `2703c79`. Later builds start React
only. The old startup choices, browser launcher, HTML, dashboard, chart
library and static routes are removed. Source developers can run the local
API alone with `--no-browser`. The desktop serves the workspace on its
authenticated loopback origin. Existing saved result and explanation APIs
stay in place. **Tools → Prior results** includes the latest single slot and
week. **Tools → Explanations** provides score details and other instructors.
The dated availability pilot remains available by [command line](jackrabbit-exporter.md#command-line-pilot).

For a startup problem, close all copies. Check the data location and repair
the installed files without moving or clearing operator data. If results
cannot be recovered or differ from finalized reports, stop work and contact
support. Record the build, action and error category without client records.
An engineering rollback requires a separately authorized compatible build
and [database compatibility checks](versioning.md#older-versions-and-newer-databases).
Do not use a historical launch switch to attempt a downgrade.

The [workflow smoke](../desktop/tests/parity.smoke.cjs) now compares React
against the synthetic expected decisions and its own saved state after a
clean restart. The Windows package reuses it with the unpacked executable,
plus maintenance, explanation and file-dialog scenarios. The operating
system dialog responses are simulated. See the [work PC checklist](work-pc-setup.md#check-the-react-workspace)
for the remaining manual checks.
