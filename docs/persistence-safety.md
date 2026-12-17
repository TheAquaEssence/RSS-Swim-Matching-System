# Persistence and Crash Safety

Aqua Essence keeps mutable runtime state under the configured application-data
root. Its settings and database use different persistence mechanisms, but both
avoid exposing a partially written logical update after a process crash.

## Settings

`settings/user_settings.json` is serialized completely to a sibling `.tmp`
file and then installed with `os.replace()`. If serialization or the temporary
write fails, the prior settings file is untouched. If replacement fails or the
process exits before replacement, startup continues to read the last complete
settings file and ignores the temporary file. A later save safely replaces the
stale temporary file.

Invalid or missing settings are treated as recoverable configuration loss: the
backend starts with defaults instead of attempting to merge a partial JSON
document. This can require the user to select input files again, but does not
alter those input files.

## Latest result

After successful generation, the app atomically replaces
`jobs/latest_result.json` with a pointer to the completed job. On restart it
checks the job ID, location and [retention period](privacy-and-data-retention.md)
before selecting the result. Startup cleanup handles deletion separately.

Both live reads and recovery require a successful result to have `ok` set to
`true`, arrays for `matches` and `unassigned`, and an object for `result_files`.
Recovery also requires a `summary` object and the job's `classes_filled.csv`.
If the pointer, job or required files are missing or invalid, the latest-result
API returns HTTP 200 with `has_result` set to `false` and no download links.
Live generation still reports solver failures.

Reopening a result allows review and export with the original IDs. It leaves
the selected input files and teaching history unchanged.

## SQLite database

Schema migrations execute inside explicit SQLite transactions and advance
`PRAGMA user_version` only in the same transaction as their schema changes.
Ordinary multi-row writes also use SQLite transactions. If the backend exits
before commit, SQLite rolls the incomplete transaction back when the database
is reopened; callers never intentionally persist half of a session import or
schema step.

Database operations close the connections they open after committing or
rolling back. This releases file handles promptly on Windows. Import steps
that share a bundle connection leave it open for the transaction owner.

The application must not copy, replace, or restore the database while the
backend is running. Upgrade and backup rules are documented in
[Database Schema Migrations](database-schema-migrations.md).

## Bundle imports

The importer stages new files in a unique private directory and builds
candidate settings separately. It records the prior settings in SQLite before
writing profiles and history in one transaction. The settings file is replaced
while that transaction is open. The transaction removes the recovery record
when it commits. Only then does the application switch the active selection.

If the process stops after file replacement but before commit, startup uses
the recovery record to restore the previous selection when the target still
matches. A failed ordinary import discards its staged files. A process crash
can leave unselected staging files under the private imports directory.
Retrying the same bundle preserves curated profiles and existing relationships.

## Reproducing a run

Each job keeps private source copies under `inputs/`. The manifest records the
source, relative copy and SHA-256 for original and prepared inputs, the selected
history and session origins, the instructor source, assignment choice and
request hash. Saved instructor profiles are limited to the effective pool on
disk. The worker, profile builder and explanation tools use job copies.
Changes to reviewed inputs invalidate a pending assignment confirmation.
These files follow the job retention policy. They can contain personal data
and must stay out of public reports.

## Scope

These guarantees cover application/process crashes and ordinary write errors.
They do not replace protected backups or guarantee recovery from storage-device
failure, filesystem corruption, malware, or abrupt power loss before the
operating system has durably flushed its caches.
