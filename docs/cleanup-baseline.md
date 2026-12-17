# Cleanup baseline for #57

On 17 December 2026 a fresh Windows clone at
[dfc532c](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/commit/dfc532c92377697e0408535d74af3091a81e5b5e)
had an empty `git status --porcelain` before setup and after verification.
It includes the fixes for #58 and #38. Work on #20, #23 and the #47 cleanup
batches is outside this baseline.

## Source checks

Repeat the [clean checkout checks](agents/checks.md#verify-a-fixed-roster-handoff)
with fresh disposable application data. This run used Windows 11 build 26300,
Python 3.14.0, pytest 9.0.2, Ruff 0.15.12, Node 24.24.0 and npm 11.6.2.
Install the desktop dependencies with `npm --prefix desktop ci --ignore-scripts`
as in source CI.

| Check | Result |
| --- | --- |
| Application factory | 5 passed |
| Independent collection under `backend/tests/` | `test_jackrabbit_roster` 10, `test_partial_run` 10, `test_run_lifecycle` 27, `test_swimmer_editor` 17, `test_matching_trust` 7 |
| Full `python -m pytest -q -rs` | 1,094 passed, 1 failed, 3 skipped, 1 warning |
| `python -m ruff check .` | Passed |
| `npm --prefix desktop test` | 29 passed, no skips |
| `npm --prefix desktop run check` | 8 files passed |
| `node --check` on tracked JavaScript under `frontend/` outside vendor directories | 13 files passed |
| Local links in 37 tracked Markdown files | All 138 inline file or directory targets resolved. Fragments and external URLs excluded. |

Full collection (`python -m pytest --collect-only -q`) yielded 1,098 unique
test IDs. Their SHA-256 was
`bd93a8e45df8cb266ceceb1cb7fff1ad36e6671dcfd34444c1ca85d53fd913e7`.
Sort the lines containing `::` in Python string order and encode each with
one trailing LF in UTF-8 without a byte order mark. Compare the lists when
the digest changes.

The [database state test](../backend/tests/test_pool_readiness.py) failed in
the full suite and in isolation. Windows returned `WinError 32` at line 122
when the test tried to remove its temporary `profiles.db` while the file was
in use. This prevented the missing-database assertions from running.

The backend smoke test skipped because the clone had no packaged executable.
The Electron GUI smoke test requires opt-in. The retention test for directory
symlinks skipped because Windows denied symlink creation (`WinError 1314`).
Starlette warned that its test client deprecated `httpx` support.

## Matching and review

The [seed 11 tests](synthetic-acceptance.md) exercised the source worker and
compared the API, saved JSON, filled CSV and PDF. The PDF check uses unique
synthetic labels to identify rows. This command passed all 38 focused tests.

```powershell
python -m pytest -q -rs backend/tests/test_synthetic_acceptance.py `
  data_generation/tests/test_acceptance_fixtures.py `
  backend/tests/test_matching_trust.py backend/tests/test_history_sources.py
```

- The two pairs in `001` and `002` stayed intact with `0201` and `0202`.
  Keep preserved `0201`. Keeping `0204` failed the second swimmer's adapted
  requirement. Reassign selected `0201`. Checks also covered the second
  swimmer's baby qualification in `001` and adult qualification in `002`.
- Swimmer `0105` received `0203` by continuity. `0106` matched `0204`.
  Review flags preserved the blocked continuity, unknown survey type and
  competing claim. Six swimmers in `005`–`008` remained visible. Across the
  four fixture variants, the reason for `008` survived export and restart
  for capacity shortage, qualification failure, request exclusion and a
  competing assignment.
- The [pair alternatives test](../backend/tests/test_matching_trust.py)
  caught both the adapted and capacity blockers for `010`. A separate probe
  reused its pair and copied the same traits to adapted-capable `020`.
  Member scores of 100.00 and 30.22 gave 46.41 in `score_group` and 65.11 in
  `tune_weights({})`. Relaxing adapted for `002` listed occupied `010` as
  eligible and dropped the capacity blocker. These are known #23 defects.

## Remaining comparisons

For each cleanup batch, compare the same inputs and collected test IDs against
its immediate parent. Account for changes from #20 and #23 separately. Record
any different assignments and verify equivalent constraints and objective
before attributing a change to a tie. Reconcile documentation links and retained
files with #54–#56. Repeat source and rendered checks after integration, then
record the fresh Windows build revision, digest, worker, offline resources,
generation, review and export results in phase 4. Installer acceptance and
release approval remain with #14 and #35.
