# Synthetic fixed-roster acceptance

Use a fresh temporary data directory and the [development environment](development.md)
from the repository root. All identities and teaching records below are invented.
Keep this exercise separate from operational data. Never install the fixture
database over an existing database.

## Run the automated check

In a new PowerShell session with the development environment activated, run the
following ([variables](development.md#environment-variables)).

```powershell
$env:AQUA_APP_DATA_DIR = Join-Path ([IO.Path]::GetTempPath()) ("aqua-" + [guid]::NewGuid())
python -m pytest -q backend/tests/test_synthetic_acceptance.py data_generation/tests/test_acceptance_fixtures.py
```

The tests create fresh fixtures and call the source app's generation endpoint
with its solver worker. They compare the API response, job JSON, filled CSV
and PDF with the input bookings, check that input bytes stay unchanged and
reject deliberately inconsistent results. They also check that restarting the
app preserves all four unassigned causes and compare two fixture generations
using the same seed. The seed controls available instructor row order.

## Inspect a run

Create a new set of inputs and a separate, empty app directory in PowerShell.

```powershell
$env:AQUA_APP_DATA_DIR = Join-Path ([IO.Path]::GetTempPath()) ("aqua-" + [guid]::NewGuid())
$inputs = python -m data_generation.acceptance_fixtures --seed 11
Write-Output $inputs
python start.py --data-dir $env:AQUA_APP_DATA_DIR
```

1. Under **Import from**, choose **Separate files for one slot** and select `classes.csv`, `swimmers.csv` and `instructors.csv`
   from the printed folder. Leave **Use saved instructor profiles** off.
2. For **Teaching history** on Import, select
   `historical_pairings.csv` from the same folder. Repeat this step whenever
   you change the class file and before each later run, because a history CSV
   applies to one successful run. Keep the supplied public reference tables.
3. Choose **Select slots**, confirm availability and choose **Match slot**. Expect eight Monday bookings from 09:00 to
   09:30, four staffed groups and six swimmers in each of the assigned and
   unassigned lists. Review the following outcomes.

| Class | Expected outcome |
| --- | --- |
| 001 | Pair with 0201. The second swimmer needs baby and adapted teaching. Previous instructor 0204 lacks adapted qualification. |
| 002 | Pair with 0202 by shared history. The second swimmer is 18. The pair is exactly one level apart. |
| 003 | Swimmer 0105 keeps 0203 with four sessions. Unknown survey type remains flagged. |
| 004 | Swimmer 0106 has one session with 0203 and gets 0204 after the competing claim. |
| 005 | Both swimmers show `qualification_failure`. 0108 lacks an age, so the booking needs one instructor with baby and adult qualifications. |
| 006 | Waits for a missing level. |
| 007 | Unknown adapted needs require an adapted-qualified instructor, and 0201 is assigned to 001. Shows `capacity_shortage`. |
| 008 | Both swimmers show `capacity_shortage` because all four usable instructors are assigned. |

For each additional cause, generate a fresh fixture with
`--unassigned-case <code>` and repeat the review. Inspect booking 008 in the
results, then reopen the app and inspect the restored result and both exports.

| Code | Change to the fixture and expected explanation for 008 |
| --- | --- |
| `qualification_failure` | The pool has no adult qualification. Swimmer 0112 needs it. |

| `competing_assignment` | A fifth instructor can remain idle. The only eligible instructor is assigned to 002, preserved for continuity. |

After reviewing the run, stop the server with Ctrl+C. In the same shell, check
the most recent successful job from this fresh directory.

```powershell
$jobs = Join-Path $env:AQUA_APP_DATA_DIR "jobs"
$latest = Get-Content -Raw (Join-Path $jobs "latest_result.json") | ConvertFrom-Json
python -m data_generation.reconcile_fixed_roster $inputs (Join-Path $jobs $latest.job_id)
```

A mismatch exits with an error. A failed run leaves the previous successful
job selected. Only check a job after confirming that generation succeeded.
To exercise assignment choices, use `keep.csv` with Keep or `unsafe.csv` with
Reassign and append `--classes keep.csv` or `--classes unsafe.csv` to the
checker command. Keep must reject 0204 on `unsafe.csv`.

## Check Explainability before and after restart

With fresh application data, **Explainability** in the sidebar should be
disabled. Opening `/xai/` or `/xai/#explorer` directly should explain that
there is no result yet and offer a link back to Matching.

After the seed 11 run, restart with the same data directory. Open
**Explainability** from the sidebar and then by direct URL. Expect six
assigned swimmers and six unassigned swimmers. Under **All decisions**, open
the pair in class `001`. **Show Calculation** should list both swimmers.
**Compare instructors** should show that `0204` lacks adapted qualification
and is already assigned.

Refreshing Explainability closes the match detail and calculation audit.
Reopen an assignment to see details and comparisons for the refreshed result.

Weight tuning and qualification relaxation are API-only comparisons. The
colour share (`color_vs_style`) ranges from 0 to 1. The pair score uses the
harmonic mean before any request bonus. Relaxing one qualification lists the
affected instructors and remaining blockers without granting eligibility.
Neither operation changes the saved proposal or runs the solver again.

## Evidence and limits

- The saved-profile test opens the generated `profiles.db` in isolation and
  selects `available.csv` by instructor ID. Profile 0299 is saved but unavailable.
  The database represents the CSV counts with distinct synthetic sessions.
  The test compares reduced history and explicitly supplies the CSV to generation.
  Run `python -m pytest -q backend/tests/test_history_sources.py` for the
  independent checks of database session selection, import and count retention.
  These tests use their own disposable database and exercise CSV, selected
  sessions and no history across generation and restart.
- The app consumes normalized swimmer fields. Under `raw/`, `students.csv`
  contains descriptive Special Needs text and blank cells. The synthetic
  fixture assumes successful capture for these rows. The version-1 CSV alone
  cannot establish that a blank cell was captured successfully.
  `students_without_needs.csv` models absent capture for 0110.
  `enrollments.csv` records fixed membership. These are adapter examples only.
  Descriptions stay in `special_needs_details` and requests stay in `notes`.
- The PDF prints names. The checker reads the current ReportLab text streams
  and compares unique labels such as `S0102 C001` and `Coach I0201` in the
  assignment and unassigned tables. It compares the printed reason for each
  swimmer with the booking's JSON reason and the filled CSV. Each unstaffed
  booking lists its original members, and the filled CSV carries the slot,
  both member IDs and `match_reason_code`. PDF checks use synthetic labels to
  identify rows. Visual layout is verified separately.
- The checker rejects invalid age or level gaps and unsafe assignments
  independently. This does not certify every app validation path, raw export
  conversion, operator readiness or the packaged Windows application.

Close the test shell when finished. Remove only the new temporary fixture
and app directories once you have finished reviewing their contents.
