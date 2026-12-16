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

The application must not copy, replace, or restore the database while the
backend is running. Upgrade and backup rules are documented in
[Database Schema Migrations](database-schema-migrations.md).

## Scope

These guarantees cover application/process crashes and ordinary write errors.
They do not replace protected backups or guarantee recovery from storage-device
failure, filesystem corruption, malware, or abrupt power loss before the
operating system has durably flushed its caches.
