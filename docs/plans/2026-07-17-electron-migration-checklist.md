# Aqua Essence Cleanup, Electron Migration, and GitHub Release Checklist

**Created:** 2026-07-17. This file now keeps only open release items, recorded
decisions and limits. Git history keeps the audit baseline, completed phases and
progress log ([last full version](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/blob/45777c7/docs/plans/2026-07-17-electron-migration-checklist.md)).
Removal of the old pull request refs is tracked in
[#77](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/77).

## Completed work

Public-release data safety, dead-path removal, the single FastAPI/CP-SAT
application, backend and frontend decoupling, the Electron boundary, the Windows
package and repository documentation are done, apart from the open items below.
Current design is in [architecture](../architecture.md) and
[decisions](../decisions.md).

Standing rule for cleanup work: preserve useful tests before removing an old
implementation. Other working rules are in
[CONTRIBUTING](../../CONTRIBUTING.md) and the
[developer guide](../development.md).

## Open items

### Release automation

- [ ] Publish SHA-256 checksums.
- [ ] Add code signing when practical.

### Final release gate

- [ ] No personal or operational data exists in the current tree, history, artifacts, or releases.
  - `main` was rewritten and verified clean on 2026-08-11.
  - **Blocked:** GitHub Support must purge the pre-rewrite objects retained by read-only PR refs #1–#6 and cached commit views ([#77](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/77)).
- [ ] Installer checksum is published.
- [ ] Release tag and application version agree.

## Limits of earlier verification

These were recorded in July 2026 and do not certify current builds.

- The Windows CI runner is not a true clean machine and never executes the NSIS
  installer.
- The first clean-machine test did not manually inspect where the installed app
  wrote data.
- Testing on additional clean Windows machines is follow-up validation, not a
  blocker for release readiness.
- Install and uninstall checks, including data preservation, were manual.

## Decisions

Resolved platform, license, solver, exporter, migration, retention, update and
signing decisions are in [decisions](../decisions.md).

### Recorded decisions

- **Data classification (2026-07-17):** `data/aqua_essence.db`, `data/source/instructors.csv`, and `data/source/pairings.csv` contain **real operational data**. The repository and installers ship synthetic data only; the real dataset is delivered to the client once, out of band (password-protected archive over a private channel), and imported into the local application-data database on first launch. Do not commit real data in any form, including encrypted blobs.
- **Public release strategy (2026-07-17):** The original development archive stays **private permanently** because its history contains real data. This public repository was seeded from a single clean initial commit of the sanitized tree with no inherited archive history.
- **Single-solver decision (2026-07-18):** Version 1 supports CP-SAT only; solver plugins are not a product requirement. `/api/solvers`, `/api/set_solver`, the `active_solver` setting, manifest discovery, the hidden frontend picker, and `.bat`/`.cmd`/`.exe` execution branches were removed. The solver entry is fixed at `solvers/python_cpsat/solver_wrapper.py`, still run in a separate process for timeout/crash isolation (`SOLVERS_DIR` remains the test seam).
- **Commit attribution:** the current rule is in
  [CONTRIBUTING](../../CONTRIBUTING.md#commit-attribution). It replaced the
  2026-08-11 rule that required co-author trailers on every non-merge commit.
