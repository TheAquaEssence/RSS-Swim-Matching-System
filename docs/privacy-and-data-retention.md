# Privacy and Data Retention

Aqua Essence processes operational records about children and staff. Those
records can include names, ages, lesson history, instructor assignments, and
free-text notes describing disabilities or support needs. Treat every real
export, generated job, database, and log as confidential operational data.

This document describes the current local application. It is an operational
policy, not a claim that the application provides regulatory compliance on its
own. The organization operating the software remains responsible for consent,
access control, retention periods, backups, breach response, and applicable
privacy-law requirements.

## Local-only processing boundary

The matching application is designed to run on the user's computer. The active
backend binds to `127.0.0.1`, and the repository contains no feature that sends
matching inputs or results to a hosted Aqua Essence service. Staff may still
move data outside this boundary themselves—for example, by syncing the app-data
directory, uploading a report, or selecting an input from a cloud-synced folder.

Use a dedicated, access-controlled app-data directory on an encrypted device.
Electron uses `%LOCALAPPDATA%\AquaEssence` for the signed-in Windows account, or the
folder [IT deployed](work-pc-setup.md#use-a-different-data-folder). Versions that used
`%APPDATA%\aqua-essence-desktop` can leave a [copy there](work-pc-setup.md#move-existing-data). [Browser development](RUN_APP.md#browser-only-development)
defaults to the repository root unless you set
[`AQUA_APP_DATA_DIR`](development.md#environment-variables) or pass
`--data-dir` to [the launcher](../start.py). The command-line option takes precedence. For development, use only
[synthetic demo inputs](../examples/demo/) and start with a fresh directory
outside the checkout. Run these commands from the repository root in PowerShell.

```powershell
$scratch = Join-Path ([IO.Path]::GetTempPath()) ("aqua-" + [guid]::NewGuid())
python start.py --data-dir $scratch
```

## Authorized operational pilots

An explicitly authorized pilot may use real data locally for the agreed scope.
Start with one 30-minute slot. The operator signs in and keeps control of
authentication. Use a separate browser profile and a private, non-synced
app-data and download location outside the repositories on an encrypted device.
Keep the source system read-only. Confirm the selected scope before exporting
and review proposals locally without changing live assignments.

Share only aggregate counts and structural discrepancies. Keep records, notes,
identifiers, screenshots and logs out of chat, development fixtures and version
control. Apply the organization's retention rules to the extension buffer,
downloads, temporary profiles and generated results as well as the database.

## What is stored

| Location under the app-data directory | Contents | Current deletion behavior |
| --- | --- | --- |
| `data/aqua_essence.db` | Instructor profiles, imported session history, pairings, import/undo history, confirmed swimmer assessments and instructor blocks. An assessment holds the Student ID, type, dates, origin and optional staff name, without a swimmer name or birth date. Verified history counts record who confirmed them and when. | Retained until records are removed in the app or the database file is securely deleted. Deleting one session removes that session and its pairings, not the rest of the database. Deactivating an assessment keeps its versions. Deleting it removes them all. |
| `settings/user_settings.json` | Preferences and paths to files selected by the user | Retained until the settings file or app-data directory is deleted. Paths can reveal usernames or folder names. |
| `data/imports/jackrabbit_<32 hex>/` | The [bundle importer](../backend/routers/jackrabbit_import.py) writes converted swimmer, class and instructor CSVs for the run. Archived links from the single-slot bundle import can be stored in SQLite. Version 3 bundles and paired CSV imports also stage a private evidence snapshot, including dates, skill candidates, support statuses, enrollment IDs and retry outcomes. A review-only import can contain just this snapshot. The original files stay in their own location. | Each import selects a fresh set of files. Earlier imports remain on disk until manually removed. A failed import can also leave files here. |
| `data/imports/readiness-*/` | Temporary converted profiles and bookings for source checks | Removed after each check, including validation failures. A crash may leave a copy here for manual removal after closing the app. |
| `data/run_edits/swimmers_<32 hex>.csv` | Each [swimmer editor](../backend/routers/swimmers.py) save writes a complete swimmer CSV and selects it for the next match. The source file and existing results stay unchanged. | Earlier copies remain until manually removed. A new import starts fresh without reusing edits. If saving the selection fails, the editor attempts to remove the new copy. |
| Weekly previews and results in `jobs/job_*/` | Per-slot enrollments, v3 evidence snapshots, selected profiles, settings inputs, warnings, summaries and solver outputs. The latest weekly job identifier is in `jobs/latest_week.txt`. | Same startup retention as other jobs. Changing weeks does not purge completed runs. User-downloaded CSVs are managed separately. |
| `jobs/job_*/` | Per-run request, normalized/imported CSVs, solver results, reports, and `profiles.json` | Application-created jobs older than 30 days are removed at backend startup. These files can repeat the most sensitive swimmer data. |
| `logs/<component>/*.jsonl` | Diagnostic events, request/job identifiers, errors, and limited subprocess output | Log files older than 14 days are removed when logging starts and during long-running sessions. Logs are not guaranteed to be free of personal data, so access must still be restricted. |
| `temp/` | Backend temporary files, such as large uploads while they are read | Normally removed when the request ends. A crash may leave a file for manual removal after closing the app. |
| `Cache/`, `Local Storage/` and other Electron folders | Chromium profile and cache for the app window | Retained until the app-data directory is deleted. |
| `resources/` | Writable copies of bundled demo/reference resources | Retained until deleted. Bundled demos are synthetic; do not replace them with operational exports. |
| User-selected files outside app data | Original Jackrabbit/CSV/XLSX inputs and any exported reports | Never deleted by the application. Their retention follows the policy of the folder or system where the user saved them. |

The repository's `.gitignore` excludes known operational locations, including
the database, jobs, logs, settings, generated data, local workbooks, staged
Jackrabbit exports, `data/imports/` and `data/run_edits/`. Ignore rules reduce
accidental commits. They do not encrypt files, restrict access, erase data or
replace a review of each commit before publication.

## Deleting operational data

1. Close Aqua Essence and make sure no matching job is running.
2. Preserve only records that the organization's approved retention schedule
   requires. Exporting a report creates another copy that must be managed too.
3. Delete obsolete sessions through the session-management UI when only those
   database records should be removed.
4. The application removes its expired `jobs/job_<32 lowercase hex>`
   directories at startup. Delete newer obsolete jobs manually if they should
   not remain until the next retention cutoff. Removing a job does not remove
   its saved session from the database.
5. Check which files the current run still needs before manually removing
   obsolete copies from `data/imports/` and `data/run_edits/`. Manage original
   inputs and exported reports separately in their own folders.
6. To remove all local application state, delete the dedicated app-data
   directory, including its database, settings, imports, edits, jobs, logs,
   and resources. If you used the source default, remove only application
   data. Never delete the checkout or its public reference tables.
7. Also remove copies from backups, recycle bins, synchronization services, and
   shared folders according to organizational policy.

Ordinary filesystem deletion may not make data unrecoverable from all storage
media. Use the organization's approved device-erasure and media-disposal
procedure when secure destruction is required.

## Retention configuration and safety boundary

The centralized defaults are 30 days for generated jobs and 14 days for logs.
Desktop/process hosts can override them with the
[retention variables](development.md#environment-variables). Shorter periods reduce exposure but can remove reports
needed for operational review, so align overrides with the organization's
approved schedule and backup obligations.

Job cleanup is deliberately narrow. It operates only in the configured
app-data `jobs/` directory, only on direct child directories using the current
cryptographically random `job_<32 lowercase hex>` naming format, and never
follows symlinks or a path outside app data. Unknown/legacy names, loose files,
original imports, exported reports, and any user-selected files elsewhere are
preserved. [Log cleanup](../core/aqua_logging.py) applies only inside the
configured application log directory. Neither [job cleanup](../core/retention.py)
nor log cleanup covers `data/imports/` or `data/run_edits/`, even when both
retention periods are zero. Cleanup is ordinary filesystem deletion, not
guaranteed secure erasure.

## Minimum operating rules

- Import only the fields needed for matching. Jackrabbit notes are shown to staff
  during review and held in memory only. They are never saved, logged, reported or
  used in matching. Blocks store only the swimmer and instructor IDs and a date.
- Do not use real names or medical/support notes in screenshots, bug reports,
  tests, demos, issues, or pull requests.
- Do not email operational datasets or place them in personal cloud storage.
- Limit app-data and exported-report access to staff who need it.
- Use synthetic data only from `examples/demo/` for development and public
  demonstrations. `data/app_samples/` is retired and ignored.
- Stop and report a suspected exposure through the organization's incident
  process; do not paste affected records into a public GitHub issue.

## Public-release checklist

Before creating a public GitHub release or source archive:

1. Review the complete Git history, not only the current working tree, for
   operational CSV/XLSX files, databases, job artifacts, logs, credentials,
   names, dates of birth, and support/medical notes.
2. Run automated secret and sensitive-file scanning, then investigate every
   finding. A clean scanner result does not replace manual review.
3. Build release artifacts from a clean checkout containing only tracked files.
4. Open representative bundled sample files and confirm they are synthetic.
5. Confirm runtime data, reports, and local configuration are excluded from the
   package and source archive.
6. If sensitive data ever entered Git history, treat it as disclosed: remove it
   with an approved history-rewrite process, rotate any exposed credentials,
   notify affected parties as required, and verify forks/caches where possible.
7. Require GitHub-provided no-reply addresses for commit authors, committers,
   and approved co-author trailers. Run
   `python scripts/check_commit_attribution.py` before publishing.

## Public commit-identity status

Public commit authors and committers must use either an ID-based
`users.noreply.github.com` address or GitHub's `noreply@github.com` service
identity. `scripts/check_commit_attribution.py` enforces that rule across the
complete current-branch history, including merge commits. Co-author trailers
are optional; a non-merge commit that has any must carry exactly the two
approved privacy-safe ones. CI runs the check on pushes and pull requests.

On 2026-08-11, the public branch history was rewritten to replace previously
published personal author addresses with the account's ID-based no-reply
address. A fresh clone of `main` contains no personal-address matches and both
CI and secret scanning pass. GitHub's read-only pull-request refs for PRs #1–#6
still retain the pre-rewrite objects, so the public-release privacy gate remains
open until GitHub Support confirms those refs and cached commit views have been
purged. Collaborators must re-clone or carefully rebase onto rewritten `main`;
merging an old clone can restore the removed history.

An in-app Clear run files action is planned after the first release
([#98](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/98)).
It removes imports, edited swimmer copies and jobs only. Removing all local
application state remains the manual step described above.
