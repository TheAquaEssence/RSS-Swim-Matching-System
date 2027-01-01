# Database Schema Migrations

Aqua Essence stores its local operational database at
`<app-data>/data/aqua_essence.db`. The application owns the schema and upgrades
it automatically during backend startup.

## Version contract

- SQLite `PRAGMA user_version` is the authoritative schema version.
- Version `0` means either a new file or an unversioned database made by an
  older Aqua Essence release.
- `backend/db.py` contains an ordered migration list. Released migrations are
  immutable: schema changes append a new migration rather than editing an old
  one.
- Each migration and its version update run in one transaction. If a migration
  fails, that migration is rolled back and startup fails; a later launch can
  retry safely from the last completed version.
- Initialization at the current version is a no-op and is safe on every launch.
- A database whose version is newer than the running application supports is
  rejected before schema changes. Open it with the same or a newer Aqua Essence
  release instead of attempting a downgrade.

The first versioned release recognizes existing unversioned databases, creates
any missing baseline tables and indexes, and adds the optional operator
attribution columns without deleting existing instructors, sessions, or
pairings.

## Counted history and bundle recovery

Version 4 adds a positive `pairings.num_sessions` count. Existing rows retain
their IDs, labels and origins, with one observation per legacy record. The
migration cannot reconstruct counts that an earlier import discarded. An
explicit import preserves supplied counts and rejects conflicting counts
without overwriting the stored record. The session list distinguishes stored
solver proposals from imported history.

Version 5 adds a single pending bundle recovery record. It contains the
target classes path and previous settings during a bundle transaction.
See [persistence and crash safety](persistence-safety.md).

## Unknown teaching qualifications

Version 6 lets `can_teach_babies`, `can_teach_adults` and `can_teach_adapted`
be null, which means not set. Earlier versions stored a placeholder in every
unconfirmed profile. The migration clears all three in each incomplete profile
and in the rows kept for undoing an import, because it cannot tell a placeholder
from an answer. Complete profiles and all other columns keep their values.

Earlier app versions cannot open the upgraded database.

## Instructor colour and style IDs

Version 7 stores `primary_color_id`, `secondary_color_id`, `primary_style_id`
and `secondary_style_id` as SQLite `TEXT`. This preserves text IDs and leading
zeroes in newly saved profiles. Version 6 stored numeric IDs, so the upgrade
cannot recover leading zeroes it no longer has. Staff may need to correct those
IDs in saved instructor profiles.

Older app versions cannot open a version-7 database. Before upgrading, close
Aqua Essence and [back up the database](#backups-and-recovery).

## Teaching evidence

Version 8 keeps existing IDs, origins and supplied counts. It makes the
positive count nullable, removes the default and adds a JSON evidence column
to each pairing. New event and enrollment rows have no aggregate count.
Deleting the session removes its evidence with its pairings. The migration
cannot recover class links discarded by older imports. Legacy solver rows
are excluded from generation and Jackrabbit enrollment alone supplies no
lesson count. See [teaching history](teaching-history.md).

Earlier application versions cannot open the upgraded database. Follow the
[backup procedure](#backups-and-recovery) before installing an upgrade.

## Swimmer assessments

Version 9 adds `swimmer_assessments`. Each row is one confirmed version for an
exact Student ID, with its type, dates and origin. At most one version per
swimmer is in use. Names and birth dates are not stored. The table starts empty.

## History count origins

Version 10 adds `count_origin`, `verified_by` and `verified_at` to each pairing.
They separate counts staff verified from counts read from a file. Existing rows
keep their values and have no recorded origin.

## Instructor blocks

Version 11 adds `instructor_blocks`. Each row is one Student ID, one Staff ID and
the date staff blocked the match. It stores no reason or note. The table starts
empty, and removing a block deletes its row.

## Upgrade and failure behavior

The desktop host should treat database initialization failure as a startup
failure and show the backend error without repeatedly restarting it. Migration
errors must not be ignored: continuing with a partially upgraded schema could
turn a recoverable migration problem into data loss.

Successful earlier migration steps can remain committed if a later step fails.
This is intentional; every committed version is a valid schema, and the next
startup resumes at the first incomplete step. The failing step itself is fully
rolled back.

## Backups and recovery

The app does not silently create database copies during migration. The database
can contain children's and staff data, so automatic copies would expand the
number of sensitive files and make retention less predictable.

Before installing an upgrade that changes the schema, close Aqua Essence and
copy the complete `aqua_essence.db` file to protected storage. Do not copy it
while the backend is running. If an upgrade fails:

1. Preserve the failed database and backend log for diagnosis.
2. Reopen it with the last compatible app release, or restore the pre-upgrade
   copy while the app is stopped.
3. Do not lower `PRAGMA user_version` manually; the schema and recorded version
   would no longer agree.

Backups contain the same personal data as the live database. Encrypt them,
limit access, and delete them according to
[Privacy and Data Retention](privacy-and-data-retention.md).

## Adding a migration

1. Append one migration callable to `_MIGRATIONS` in `backend/db.py`.
2. Make it accept both the exact prior version and realistic legacy state where
   appropriate. Use catalog/`PRAGMA table_info` checks for additive changes.
3. Keep all statements inside the transaction supplied by `init_db()`; do not
   call `commit()` or use `executescript()` in the migration.
4. Add tests for a fresh database, upgrade from the previous version, retry or
   repeat initialization, preservation of existing records, and rejection of a
   future version.

