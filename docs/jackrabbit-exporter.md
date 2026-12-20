# Jackrabbit Exporter Integration

The Jackrabbit Exporter browser extension is maintained as a separately
versioned project:

- Repository: <https://github.com/TheAquaEssence/jackrabbit-exporter>
- Initial visibility: private pending privacy and public-release review

The extension source is intentionally not vendored into Aqua Essence. The two
projects integrate through a versioned downloaded bundle rather than runtime
code.

## Compatibility boundary

Aqua Essence owns bundle validation, CSV conversion, source selection, and
database import. The exporter owns browser permissions, Jackrabbit page
extraction, buffering, and bundle generation.

The development importer accepts Jackrabbit Exporter 1.1.0 bundles with
format version 1 or 2. The released 0.2.0 contract remains version 1.

The only supported bundle handoff is
`aqua_essence_jackrabbit_export.json`, produced by Jackrabbit Exporter 1.1.0,
with:

- `format`: `aqua-essence-jackrabbit-export`
- `format_version`: `1` or `2`
- `exporter`: `{"name": "Jackrabbit Exporter", "version": "1.1.0"}`
- `exported_at`: a timezone-aware ISO-8601 timestamp
- a `files` object containing the CSV payloads below

Changes to the following exported headers must be coordinated and tested in
both repositories:

- `jackrabbit_students.csv`
- `jackrabbit_classes.csv`
- `jackrabbit_staff.csv`
- `jackrabbit_pairings.csv`

The `files` object must contain exactly those four names. Students and classes
must contain data rows. Staff and pairings may be header-only; class
`instructor_id` values supplement missing staff identities without inventing
status, position, qualifications, or matcher-owned profile attributes. The
desktop import rejects unknown formats, versions, metadata, file keys, and
headers that do not match the declared version before it changes selected sources.

### Version 2 capture evidence

Version 2 appends `Notes Capture Status` and `Special Needs Capture Status`
in that order to the student header below. All other headers stay identical.
Each status applies to its own field and student.

| Status | Required text | Import behavior |
| --- | --- | --- |
| `captured` | Nonempty | Review notes using existing request rules. A Special Needs description requires adapted teaching. |
| `blank` | Empty | The source was read successfully. Blank Special Needs means adapted teaching is not required. |
| `failed` or `not_captured` | Empty | Warn about missing notes. Leave adapted teaching unknown for missing Special Needs evidence. |

Contradictory text and status reject the bundle before any source changes.
Version 1 still treats an empty Special Needs field as unknown.

### Locked format-version-1 headers

Header spelling, capitalization, and order are part of the contract. Each
embedded CSV must use exactly one of these header rows:

```text
jackrabbit_students.csv
Student ID,Student First Name,Student Last Name,Family,Status,DOB,Age,Current Classes,Skill Level,Notes,Special Needs

jackrabbit_classes.csv
Class ID,Class,instructor_id,Instructors,Days,Start Time,End Time,Location,Status,Session,Start Date,End Date,Cat 1,Open,Size

jackrabbit_staff.csv
Staff ID,Name,Status,Position,Instructor

jackrabbit_pairings.csv
swimmer_id,class_id,instructor_id,class_name,session,status
```

The CSV payloads follow RFC-style CSV quoting: commas, doubled quotes, and
embedded CR/LF are preserved when a field is quoted. Students and classes must
produce at least one usable converted record; a non-empty payload made only of
invalid required rows is rejected with a reviewable error.

The desktop app converts each embedded CSV independently, selects the classes
and swimmers for the next run, adds only instructor identities missing from
the database, preserves existing curated instructor profiles, and imports
archived enrollment links by Jackrabbit session without inferring lessons. Skipped optional pairing rows are
reported as warnings. New identity-only instructor records remain incomplete
and cannot be used for matching until an operator explicitly completes their
colors, styles, and teaching qualifications in Data & settings. Unknown
qualifications are treated fail-closed, never as an affirmative certification.
Student, class, staff, swimmer,
class-assignment, and instructor xIDs remain strings so leading zeroes survive
conversion, matching, persistence, and output generation. Multi-instructor
assignments are keyed by `(Class ID, instructor_id)` and retain the original
Class ID on every row.

Do not copy real student, instructor, enrollment, medical, or session data
between repositories for testing. Use synthetic fixtures and invented
identifiers.

## Operator pilot for one slot

Use an authorized workstation and a dedicated, access-controlled app profile
outside the checkout. See [privacy and retention](privacy-and-data-retention.md).
The import writes instructor identities and history to the profile. Keep the
pilot separate from the working database. Do not upload bundles, logs, reports
or screenshots for troubleshooting.

1. Pick a known 30-minute slot. Record counts from Jackrabbit for booked
   classes, individuals, fixed pairs and swimmers. Confirm the instructor
   pool with the manager. A staff directory or existing assignment does
   not establish availability.
2. Start with a fresh exporter buffer after preserving any needed prior
   download. Capture each filtered student and class list page, including
   every member of each booked group. Check the exporter diagnostics.
   Capture the relevant staff and intended history. Download the bundle.
3. Import into the pilot profile. Compare unique class IDs and active
   enrollment links with Jackrabbit locally. Repeated class rows for
   instructors count once. Archived rows must never create bookings.
   Stop if a class or member is missing, duplicated or moved. Review
   empty classes separately. Do not split an oversized group.
4. Verify ages, current RSS levels, adapted needs and requests against the
   source. Check both members of each pair. Resolve unknowns and confirm
   qualifications. Choose only the confirmed available instructor IDs for
   the slot. Verify the history source and session selection.
5. Generate and review Keep and Reassign separately when existing
   assignments are present. Compare each to the same input and history.
   Check qualification limits, exclusions, instructor uniqueness, and
   any changes from the manager's assignments. Record the reason for
   differences. Do not treat the pilot as an approved roster.
6. Reconcile the exported CSV and report with the source. Assigned plus
   unassigned bookings must equal booked groups. Assigned plus unassigned
   swimmers must equal individuals plus twice the number of fixed pairs.
   Check that padded IDs and fixed membership survived. Keep files local
   and follow the organization's retention policy.

For feedback, share only approved aggregate counts, elapsed times and
categories of discrepancies. Exclude names, IDs, notes and individual
support details. Repeat for a busy slot before expanding the pilot.

### Detected slots

Open **Slot matching** and select **Detected slots · one pool**. The app groups
active RSS classes by weekday, time and applicable registration period.
The date shown is the first matching weekday within that period. Confirm
exceptions locally. A date range does not prove a lesson took place.

Use an ID list for saved profiles or a complete profile CSV. Verify levels
individually against the source. Versions 1 and 2 cannot identify which
skill is current. Review the [file handoff](phase-one-handoff.md) for limits.
Override the default by slot or booking and preview the locks. Release
conflicting Keeps before confirming availability. Retained results in the
same workspace block overlapping slots. Changing inputs starts a new review.
After restart, recovered results are read-only.

### Weekly pilot with dated availability

Open **Slot matching** and choose **Dated weekly pilot** for a full week, or **Matching** for one slot.
Both use the same generation service separately for each 30-minute slot.
Use one location and one Monday-through-Sunday week. Check the date range
and weekday of each active class. The pilot assumes weekly recurrence within
the inclusive Start Date and End Date. It cannot detect cancellations,
holidays, temporary substitutions or other exceptions absent from the export.

Supply a separate UTF-8 availability CSV with exactly these columns.
The example is synthetic. Use local pool time, numeric string IDs with
leading zeroes, ISO dates, and 24-hour times.

```csv
instructor_id,date,start_time,end_time
00301,2026-09-07,09:00,12:00
00301,2026-09-07,13:00,15:30
00302,2026-09-08,09:30,11:30
```

Each row must fall within the selected week. One interval must cover the
whole lesson. Split shifts use separate rows. Back-to-back lessons are
allowed. An absent row never grants availability. Choose saved profiles or supply a complete
instructor profile CSV in the [matching input format](../USER_MANUAL.md).
The staff directory and previous assignments do not grant availability.

In **Dated weekly pilot**, select the Monday, the Jackrabbit JSON bundle and
the availability CSV. Choose saved profiles or a profile CSV, then choose
Keep or Reassign for the entire week. Choose a [reviewed history CSV](teaching-history.md) or the database sessions
selected in History settings. Leave both blank to exclude history. Archived bundle links are
excluded. A preview snapshots the selected sources and reference tables.

**Preview slots** shows the enrolled swimmer count, fixed bookings and
available instructor count for each slot. These counts do not guarantee
eligibility. Check warnings before selecting **Generate week**. Each swimmer
counts once per booked slot. Use **Pause after slot** to stop between slots
and **Resume week** to continue during the same app session.

Review **Needs review** and expand **Details**. Download the summary for all
slots, including blocked slots. The combined CSV contains only generated slots
and includes their unassigned bookings. Each generated slot also has a CSV
link. Downloads ignore the display filter. The latest weekly run is separate
from single-slot Results. After restarting, completed exports remain available
until job cleanup. Preview the files again for unfinished work. Download any
needed outputs before replacing the current week.

#### Command-line pilot

From the repository root with the development environment active, specify
a new private output folder outside the repository. Example in PowerShell:

```powershell
python -m scripts.weekly_pilot `
  --bundle "$private/aqua_essence_jackrabbit_export.json" `
  --availability "$private/availability.csv" --profiles "$private/instructors.csv" `
  --monday 2026-09-07 --choice reassign --no-history --output "$private/pilot-01"
```

Set `$private` to the access-controlled working directory first. Use
`--choice keep` to preserve eligible assignments or `--choice reassign` to
reconsider them throughout the batch. Select `--history PATH` for a reviewed
historical pairings CSV instead of `--no-history`. Archived links in the
bundle are never automatically applied.

Check `summary.csv`, the top-level `review.json` and each slot folder.
A complete count means all groups received an assignment. Still review
warnings and compare against the original bookings. Overlapping slots,
missing availability and invalid fixed groups require review. Their class
and enrollment files remain available. Independent slots continue. Exit
status 1 means at least one slot needs review. Invalid week-wide inputs
stop processing. A new run requires a fresh output folder.

Reconcile by swimmer-bookings, counting a returning swimmer once per booked
slot. Review each generated `classes_filled.csv` for unassigned groups.
The output folder also includes private working files, jobs and logs.
This command does not perform desktop startup cleanup. Apply the same
retention policy to the entire folder.

## Public-release gate

Before changing the exporter repository to public visibility:

1. Review every revision for operational data, credentials, and internal-only
   Jackrabbit implementation details.
2. Rewrite or squash history if personal author email addresses should not be
   published.
3. Configure a private security-reporting channel.
4. Review browser permissions and the privacy statement.
5. Confirm CI passes from a clean clone.
