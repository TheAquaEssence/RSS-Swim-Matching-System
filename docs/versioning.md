# Versioning and Changelog Policy

Aqua Essence uses semantic versioning for public desktop releases:

- major: incompatible user-data, API, or operational workflow changes;
- minor: backward-compatible features;
- patch: backward-compatible fixes and documentation changes.

The canonical application version is `desktop/package.json`. Release tooling
must propagate and verify that version in packaged metadata, installer names,
Git tags, and health/release responses. Release tags use `vMAJOR.MINOR.PATCH`.

Every user-visible change belongs under `Unreleased` in the root
`CHANGELOG.md`. At release time, move those entries into a dated version
section, update the application version, generate release notes from that
section, and publish checksums for installer artifacts.

Pushing a matching `vMAJOR.MINOR.PATCH` tag runs the Windows packaging workflow
and publishes a GitHub Release only after `scripts/prepare_release.py` verifies
the tag, `desktop/package.json`, backend health version, installer filename,
and changelog section agree. The release contains the NSIS installer and a
generated `SHA256SUMS`; ordinary branch and pull-request runs never publish a
GitHub Release.

Pre-1.0 releases may change internal APIs, but database migrations and user
data must still follow the compatibility and backup rules documented in
`database-schema-migrations.md`.

## Rolling back a bad release

The app has no auto-updater. An installed copy changes version only when someone
runs an installer, so rolling back means withdrawing the bad download and then
repairing affected computers.

### Withdraw the release

1. Mark the bad GitHub Release as a pre-release, say why in its notes and mark
   the last good one as latest:
   `gh release edit vBAD --prerelease` and `gh release edit vGOOD --latest`.
2. Do not move, delete or reuse a released tag or version number.
3. Prefer fixing forward: release a higher patch version through the normal tag
   workflow. This is the only choice when the bad release is the first one.
4. Check whether the database schema changed before telling anyone to install
   an older version: `git diff vGOOD vBAD -- backend/db.py`.

### Older versions and newer databases

An older version **cannot** open a database whose schema is newer than it
supports. The backend checks `PRAGMA user_version` before any schema change,
stops, and leaves the database unmodified. A packaged build shows two errors:
an "Unhandled exception in script" box naming the schema version, then, after
about 30 seconds, "Aqua Essence could not start" with a startup timeout and the
same message in the backend diagnostics. Its advice to reinstall does not fix
this case.

A release that changes data without raising the schema version gets no such
protection. An older version opens that database as usual.

### Repair a computer

1. Close Aqua Essence. Copy the whole application data folder, by default
   `%LOCALAPPDATA%\AquaEssence`, to protected storage. Versions up to 0.2.0 use
   `%APPDATA%\aqua-essence-desktop` and will not see data saved by newer versions. It holds personal
   data, so follow
   [privacy and retention](privacy-and-data-retention.md).
2. If the schema did not change, run the previous installer and check it against
   that release's `SHA256SUMS`. The installer does not block a downgrade. It
   replaces the installed program and keeps application data, as does
   uninstalling.
3. If the schema changed, install a fixed newer release. To go back instead,
   first restore the `aqua_essence.db` copy taken before the upgrade, then
   install the previous version. Changes made since that copy are lost. The app
   makes no automatic backup, so
   [copy the database before each upgrade](database-schema-migrations.md#backups-and-recovery).
   Never edit `user_version` by hand.

The database is not the only saved data. An older version rewrites
`settings/user_settings.json` with only the settings it knows, and replaces an
unreadable file with defaults. It keeps edited reference tables under
`resources/` as the newer version left them.

### Not tested before the first release

No release exists yet, so there is no earlier installer to return to. These
steps come from reading the code and installer templates. The newer-schema
rejection has an automated test, and its packaged errors were checked once with
a database marked as newer. Still unverified:

- installing over, downgrading and uninstalling with real installers, including
  whether application data survives;
- an older published build reading settings, jobs and reference tables written
  by a newer one;
- the `gh release` commands above and the replacement download.

Run these on a clean machine once two builds exist.
