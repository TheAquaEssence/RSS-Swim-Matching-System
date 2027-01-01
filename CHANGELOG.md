# Changelog

All notable user-visible changes are recorded here. Versioning follows
[docs/versioning.md](docs/versioning.md).

## Unreleased

- Show swimmer and instructor names during booking review, with IDs beside them.
  Concerns, notes and actions for a booking now sit together in one card, and the
  review comes before the report downloads.
- Redesign the PDF reports as tables with the day, instructor, swimmers, lesson
  type and status. Whole ages no longer print as decimals.
- Start new installations without demo files selected.
- Show only the slot totals that apply, and use plain wording in place of
  technical labels. **Detected slots** is now **30-minute slots**, and **Dated
  weekly pilot** is now **Full week by date (trial)**.
- Correct the ready message, which ended in "Excluded: undefined".
- Treat 1:1 classes as private and 2:1 classes as semi-private in every Jackrabbit
  export. Private bookings now win tied teaching-history claims.
- Show Jackrabbit notes beside each swimmer during review. **Don't match with this
  instructor** blocks an instructor for a swimmer in this and later imports until
  staff remove it. Notes are never saved, reported or used in matching.
- Keep returning swimmers with their most recent instructor before filling other
  bookings. An open booking now names the possible swap, which staff preview and
  apply. When that instructor is not available, prefer the past instructor with the
  most lessons without leaving a booking open. A lesson count without dates makes
  a backup.
- Accept Jackrabbit exports that include past classes with dates and instructors
  (format version 4). Matching now prefers each swimmer's most recent
  regular-term instructor for 12 months, using lessons estimated from class
  dates. Summer classes, admin errors and no-shows do not count. Unclear classes
  and swimmers whose past classes could not be read are flagged.
- Keep confirmed teaching history when an archived enrollment link names another
  term or instructor. Links stay listed for review and add no lessons.
- List the reason, count and row numbers for invalid history and pairings rows.
- Match fixed slots with minimum-cost flow in place of CP-SAT. The priority
  order is unchanged. When several instructors are exactly equal under every
  rule, the suggested instructor can differ from earlier versions.
- Explain unassigned fixed bookings in review and exports, with reasons for
  missing information, qualifications, blocking requests, capacity and competing
  assignments.
- Keep blank instructor qualifications, colors and styles as **Not set** until
  staff choose a value. Both instructor editors offer **Yes**, **No** and **Not
  set**, and Matching lists what each incomplete instructor still needs.
- Edit qualifications in the selected instructor file with **Edit instructor
  profiles**, which replaces **Edit styles and colors** and writes only the
  fields that changed.
- Remove the **Default instructor profile** setting.
- Reset the qualifications of incomplete saved profiles to **Not set** when the
  database is upgraded. Earlier app versions cannot open the upgraded database.
- Store data in `%LOCALAPPDATA%\AquaEssence` instead of the roaming profile. Data
  from earlier versions is not moved or changed. The app points it out before
  starting empty. See [work PC setup](docs/work-pc-setup.md#move-existing-data).
- Let IT choose the data folder with the installer's `/DATADIR` option. Startup
  stops with the folder and reason if data cannot be saved there.
- Save edited instructor workbooks that are on a different drive from Windows.
- Upgrade Pillow, `python-multipart`, pytest, Electron and desktop build
  dependencies to patched versions.

## 0.2.0 — 2026-08-14

### Added

- Added strict import support for Jackrabbit Exporter 1.1.0 format-version-1
  JSON bundles, including header-only optional data, staff identity
  supplementation, multi-instructor class assignments, and leading-zero xID
  preservation. Identity-only staff remain fail-closed and must be completed
  before matching.

### Changed

- Redesigned the desktop interface around dedicated Matching, Results, Data &
  settings, and Explainability workspaces while preserving the existing light
  and dark color themes.
- Unified review drawers, editors, historical-session controls, result filters,
  and loading, empty, error, focus, and disabled states.

### Accessibility

- Added keyboard-operable secondary workflows, focus restoration for dialogs
  and drawers, view-heading focus management, descriptive window titles, live
  status announcements, reduced-motion behavior, and duplicate-run prevention.

## 0.1.0 — 2026-07-21

### Added

- Local-first FastAPI, CP-SAT, XAI, and Electron application architecture.
- Frozen Windows backend and NSIS packaging workflow with packaged smoke tests.
- Synthetic demonstration data, explicit application-data storage, retention,
  transactional database migrations, and persistent structured logging.
- Complete locked Python runtime inventory, bundled license archive, and
  CycloneDX SBOM verification.
- Tag-gated GitHub Release automation with generated release notes and
  SHA-256 installer checksums.

### Changed

- Separated the Jackrabbit Exporter into its own private repository pending a
  privacy and public-release review.
- Consolidated repository architecture, development, contribution, security,
  script ownership, and documentation guidance.
- Refreshed the Matching and Explainability interfaces while preserving the
  offline-only runtime contract.

### Fixed

- Restored native Classes and Swimmers file dialogs in sandboxed packaged
  Electron builds.
- Replaced solver-owned filesystem paths with authenticated result-download
  URLs for PDF and CSV exports.

This entry establishes the changelog baseline; earlier implementation detail
remains available in dated historical documents and Git history.
