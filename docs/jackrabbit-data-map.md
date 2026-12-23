# Jackrabbit data sources and manager input

> **23 December 2026 · Owner decision pending manager review.** The
> [current matching specification](matching-spec.md#decision-29--suspend-swimmer-levels-pending-manager-review)
> supersedes earlier RSS requirements below. Skip skill capture and level
> checks. Keep fixed private and semi-private swim lessons together, review
> age gaps over two years and check both swimmers’ teaching requirements.
> [Identify RSS](matching-spec.md#identifying-rss-bookings) from CAT 1 or,
> when blank, the class title. Review conflicting or missing evidence per booking.

Start with the [Phase 8 field verification](jackrabbit-field-verification.md)
for dated exporter observations and current desktop evidence. The September observations below
describe earlier capture paths. In particular, the local exporter now attempts
RSS and text capture and checks class roster pagination. This does not verify
the extension installed at a particular workstation.

Reviewed 7 September 2026 against the adjacent Jackrabbit Exporter 1.1.0 source,
its version-1 bundle contract, and the desktop importer. A subsequent read-only
authenticated UI inspection confirmed the structural findings below. A field
left blank by the exporter is not proof that Jackrabbit cannot expose it.
No operational records or field values are reproduced here.

## Live field discovery — 7 September

The following records field availability, not completeness across the account
or a tested exporter change. No website records or settings were changed.

| Page | Confirmed structure | Implication |
|---|---|---|
| Student Summary | DOB input (`BirthDate`) | The existing student-detail scraper leaves a field blank that this page exposes. |
| Student detail document | Special Needs and Disabilities text areas (`SpecialNeeds`, `Disabilities`) | Potential capture sources; do not infer a diagnosis or a verified boolean from arbitrary text. |
| Student Skills/Levels | Category, Skill/Level, Subskill, Date Started, Date Attained, Date Due, Notes | Individual skill records exist. Their mapping to the required RSS level is unresolved; no RSS-number marker was found in the inspected visible skill table. |
| Student Misc | Roll Notes text area and five generic custom fields labelled Field1–Field5 | Actual note text has a potential source beyond list counts. No named swimmer-type field was identified in these labels; custom-field usage remains unknown. |
| Student Classes | Current, future, waitlist and past enrollment structures with class, session and instructor columns | Enrollment categories must be distinguished when building a roster or history. |
| Class Enroll List | StudentId, StudentName, AgeWithMonths and BirthDate column keys; first/previous/next/last page and records-per-page controls | Confirms the ID-based membership source; full pagination capture remains unverified. |
| Staff Certifications | Name, Type, staff/certification status, Certified on, Expires on, Paper copy | Certification data exists in Jackrabbit. Mapping it to baby/adult/adapted teaching permissions, completeness and capture support remain unverified. |

The current staff export still carries identity/role fields only. App-owned
capability entry remains the current contract; instructors fill these fields in
the app's instructor panel. The certification screen does not replace that input.
Likewise, Roll Notes is not assumed to contain every relevant note or preference.

## What the exporter supplies

### Baby-program enrollment check

Read-only inspection found baby-aged swimmers enrolled under `New Babies` and
`Returning Babies`. Some students had both program labels among their listed
classes, so a student-wide class-label string cannot by itself establish the
level for the selected booking.

Two baby profiles were inspected without retaining identities or personal field
values. The New Babies example had no Skills/Levels records. The Returning
Babies example had both New Babies and Returning Babies skill entries under
category `Aqua Babies`, including subskills. Neither level's inspected entries
had started or attained dates, so progress dates did not resolve which was
current. This is a small sample, not an account-wide completeness finding.

The evidence supports preserving the named baby-program level from the selected
booked class, checked against enrollment membership. It does not establish an
RSS 1–12 equivalence. Proposed representation: retain program and named level
separately from RSS level, with no invented RSS number for baby programs. This
representation and the non-RSS pair-validity rule still need owner agreement;
the existing age-based baby-capability requirement remains in force.

### Skill and qualification mapping follow-up

Read-only live inspection of Manage Skills/Levels confirmed the category
`Ready Set Swim` with explicit names `Ready Set Swim 1` through
`Ready Set Swim 12`. These names map directly to RSS integers 1 through 12.
The inspected code fields were blank, so the skill name/category supplies the
semantic mapping; an implementation should preserve source identity as well.

The catalog also contains separately named baby programs and Next Wave. No
RSS-number equivalence was established for these. Do not coerce them to an RSS
level. The matcher currently requires levels 1–12, making non-RSS input handling
an outstanding product/data-contract question.

This confirms the catalog naming, not which record to select for a student.
Started, attained and due dates represent different states. The owner confirmed
matching uses the level currently being learned: completed RSS 3 and now learning
RSS 4 means level 4. How the importer identifies that current record among
multiple, completed or missing records still needs implementation and validation.
Do not select the highest recorded number or add one to an attained level by
assumption.

The inspected staff certification listing included general certificate labels
such as AE Swimming Instructor, Swim for Life, National Lifeguard, Standard First
Aid and Lifesaving Instructor. This was a paged subset, not the full catalog.
None of those labels alone establishes `can_teach_babies`, `can_teach_adults`,
or `can_teach_adapted`. The account received a NotAuthorized page when opening
Manage Certifications. Full catalog coverage and eligibility equivalences could
not be confirmed.

The owner subsequently confirmed that instructors fill the three teaching
permissions themselves in the matching app's instructor panel. Certificate-to-
permission mapping is therefore unnecessary for this release. No additional
manager approval step was requested. The existing editor exposes Babies, Adults
and Adapted fields; no staff eligibility was changed during this inspection.

The exporter downloads one JSON bundle containing students, classes, staff, and
enrollment/teaching links as four CSV payloads. This is richer than the standalone
Excel files previously inspected. The existing bundle should be the integration
starting point; whether it replaces the proposed two-CSV operator interaction
remains a product decision.

| Matching information | Current capture | Manager responsibility / remaining work |
|---|---|---|
| Student identity | Numeric string xID from list/detail pages, plus names | Resolve missing IDs; never generate replacements from names |
| Class identity and booked membership | Class-detail enrollment yields student xID + class xID, including blank instructor; student detail yields current/past class links | Import active links as immutable booked groups; do not ask managers to recreate pairs already booked |
| Day, times, location, session | Class list fields; fallback parses class label and assumes a 30-minute duration/end time and ratio-derived size | Validate the selected slot and identify derived values; class capacity does not prove actual enrollment |
| Age / DOB | Student list and class enrollment grids when exposed; student-detail capture leaves both blank | Complete unresolved values before qualification checks |
| Individual RSS level | Every student capture path reviewed wrote an empty Skill Level | Supply the current individual RSS level. Neither import path uses a class label as a level. |
| Swimmer type | No field or capture path | Proposed app-owned intake/profile field, unless a verified Jackrabbit custom field is found; unknown is not a verified type |
| Relevant needs | Student list reads SpecialNeeds or Disabilities; detail paths leave blank | Confirm missing/ambiguous needs; absence is not a negative answer |
| Actual notes / preferences | Split-list path copies Notes cell, often a count; other student paths leave blank | Verify whether detail notes are accessible; counts cannot supply note text |
| Instructor identity | Staff list/detail xIDs and basic status/role; assigned class instructors can supplement staff | Explicitly supply/select the available pool for this slot; active staff or existing class assignments do not establish availability |
| Instructor colors/styles and qualifications | Not in the authoritative staff CSV contract | Maintain and verify these profiles in the app; curated Excel fields are not evidence of Jackrabbit capture |
| Teaching continuity | Staff history fetches classes and current/drop-list enrollments; student detail also reads past enrollments | Keep optional teaching history separate from current bookings; verify session/recency semantics |

## Student conversion for standalone files and version-1 bundles

Both paths use `import_students`. A missing or invalid age or current RSS
level stays blank for review. Age zero is valid when explicitly supplied.
The fixed roster keeps the affected booking together and unassigned while
other complete groups can match. Unknown survey type permits matching.

Descriptive Special Needs text requires adapted teaching. The converter
preserves it in `special_needs_details` and sets `has_special_needs` to
`True`. Internal
files and explicit boolean columns such as `Has Special Needs` retain their
flags. The Jackrabbit `Special Needs` column is descriptive even when the
only text in the cell is `0` or `1`.

Version 1 cannot distinguish a failed capture from an empty field. Its blank
cells require review. The converter can accept separate capture evidence
keyed by the exact student ID via `special_needs_capture`. A successful
capture with an empty cell means `False`. Failed capture, a missing column
or a missing cell leaves eligibility unknown. The version-1 headers are
unchanged. Supplying reliable evidence still requires exporter work.

Notes counts supply no request text. For text requests, separate clauses
with semicolons and use an exact instructor name after `prefer`, `always`,
`avoid`, `no` or `never`. The first two express preferences. The last three
exclude matching names. Review unsupported wording, conflicting requests
and names with zero or multiple matches in the selected pool. Exclusions ignore
letter case. Preferences use the exact spelling and case. A shared name can
affect multiple instructors.
These checks cannot establish that every request was captured or understood.

## First implementation priority

Implementation update: the matching app now builds fixed groups from active
enrollment links and sends only archived links to the history importer. The
paragraph below describes the original defect addressed by this first batch.
Missing-profile partial matching, source completeness checks, manager completion
and full fresh-run isolation remain outstanding.

The exporter already emits active enrollment links with no instructor, but the
desktop bundle route passes the pairings payload only to the history importer.
That importer skips rows without swimmer ID, instructor ID, or session. It does
not construct the fixed roster from the active student/class links. Class-detail
capture also leaves session blank, so these links are lost to the matching
workflow even when IDs were extracted correctly.

Implement a distinct roster conversion using active student/class links joined
to the selected class metadata. Deduplicate enrollment membership independently
of instructor history. Preserve fixed individuals/pairs and blank assignment
cells, reject unsupported group sizes and ambiguous memberships, and validate
one slot. Do not use family names, capacity, or historical instructors to create
groups. Confirm capture completeness before treating a visible subset as a full
roster; student/class detail scraping currently reads visible enrollment rows.

The class-list export alone fetches instructor IDs, not current enrollment
membership. A roster capture workflow must obtain those enrollment links too.
Existing instructor-filled class records must not silently become preassignments
under the release contract.

## Exporter issues to address before relying on automated import

- Split-table student extraction continues joining left/right rows by index even
  after a row-count mismatch. This can associate one student's identity with
  another student's age or needs; reject ambiguous alignment instead.
- Blank instructor IDs are currently reported as incomplete class extraction.
  Unassigned booked classes are an expected input for this release and need
  appropriate messaging.
- Buffer merges fill blanks but retain the first nonblank value. Recapture can
  retain stale information; define refresh/conflict behavior and use a cleared
  buffer for a fresh capture until that is resolved.
- Bundle generation requires students and classes but permits header-only staff
  and enrollment payloads. Bundle validity is not matching readiness.

These are source findings, not claims of reproduced failures in the current
Jackrabbit account. The exporter's 20 automated tests and syntax checks passed;
they do not establish live field availability or complete roster capture.

## Live discovery still needed

Inspect authorized student skill/progress, notes, relevant-needs, and custom-field
screens, and class enrollment pagination/filtering. Record only field names,
availability and extraction behavior. Check whether individual RSS levels and
swimmer types are stored there, and whether actual note text is available without
unrelated sensitive data. Use synthetic fixtures for any resulting tests.

After this check, confirm the manager completion form and bundle-based operator
flow. Do not require duplicate manager entry for information reliably available
from Jackrabbit, and do not turn missing source data into invented defaults.

## Source locations

Exporter repository: `jackrabbit-exporter`, adjacent to this repository.

- `content.js`: `scrapeClassesExport`, `scrapeClassDetail`,
  `scrapeStudentDetail`, `readStudentsFromPageDom`, `scrapeStaffHistoryBulk`,
  and `deriveClassSchedule`.
- `utils/csv_builder.js`: exact headers, diagnostics, and bundle generation.
- `background.js`: partial-row merge behavior.
- Desktop: `backend/routers/jackrabbit_import.py`,
  `backend/jackrabbit_bundle.py`, `backend/csv_import.py`, and
  `backend/db.py::import_jackrabbit_pairings_csv`.
