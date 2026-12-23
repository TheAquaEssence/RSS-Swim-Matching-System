# Jackrabbit field verification

22 December 2026 · Phase 8 · [Earlier source observations](jackrabbit-data-map.md)

## How to read this record

The observations below describe the earlier local exporter and initial flow
build. “Current” in the tables means at that inspection. The [desktop
evidence summary](matching-implementation-gaps.md) supersedes those software
observations. The [version 3 contract](jackrabbit-exporter.md) supports
independent evidence and retry outcomes in synthetic imports. The installed extension, account settings and live
completeness require independent verification. A recognized column establishes
format only. The four standalone files are not a versioned JSON bundle.

## One-slot read-only verification

The live class detail and enrollment grids agreed with the scoped source
files on active membership, assigned staff, weekday, time, registration
window, session label and maximum size. The visible session value did not
establish a stable term ID. The attendance grid's presence did not establish
actual attendance or the identity of the instructor who taught each lesson.

Two capture limitations affect eligibility.

- The skills grid spans multiple pages and includes subskills. Check every
  page and evaluate distinct parent RSS entries using Date Started and Date
  Attained. The first displayed skill can already be attained. A class link
  can be absent or point to several unfinished levels. Under the owner's
  [booked-class rule](matching-spec.md#decision-29--identify-the-current-rss-level),
  multiple unfinished levels can be resolved when exactly one distinct active
  level links to the booked Class ID and the evidence agrees. If none links,
  a single RSS level named in the booking can provisionally select an
  unfinished candidate after complete capture. A verified empty skill history
  or a history containing only attained RSS levels also permits a single
  explicit RSS level from the booked class name. When one active level and
  one explicit booked level disagree, use the booked level provisionally.
  Require confirmation if the disagreement could change pair eligibility.
  After one unsuccessful retry, a single explicit booked level can also
  be used provisionally with a **Data capture failed** flag. Flag each
  provisional choice for review and distinguish the source. The current Skill Level
  column cannot preserve candidate states, class links or the difference
  between a successful empty read and a failed capture.
- Student detail exposes separate Special Needs and Disabilities fields.
  The latter can be populated when the former is blank. The current detail
  capture reads only Special Needs. A successful blank read of that field
  cannot establish that both fields are empty. The owner approved
  [requiring adapted capability and flagging the booking](matching-spec.md#adapted-teaching-evidence)
  when either field contains descriptive information. Preserve independent
  capture statuses. Staff can correct the requirement without changing the
  source record. Never infer a diagnosis or an instructor's qualifications.

The isolated pilot used a locally assembled version 2 input with one
scheduled weekday, confirmed membership, external staff profiles and only
unambiguous current levels. It used the single-slot import API and Reassign.
No change was made to the original files. The CSV and database history
paths agreed on reduced evidence and assignments. The assignment and
analysis reports preserved every booking and the unassigned report matched
the open set in both CSV and PDF. This verifies the scoped handoff, not
automatic import of the original multi-day files or the installed extension.
That build still held large age gaps. The approved rule now warns only.

## Capture and retry evidence

The [approved retry rule](matching-spec.md#one-retry-pass-per-export) covers
the entire export. Collect all eligible failures before the one automatic
retry pass. Group failures by file, source record and field. A single source
read can resolve multiple cells. A paginated grid may still require several
requests. Preserve successful values and distinguish verified empty reads,
failed reads and fields never collected.

| Evidence needed in the app | What the local exporter and desktop support today |
|---|---|
| A single summary of affected records, recovered cells and unresolved fields per export | Local capture paths report individual failures and progress. No coordinated retry pass or shared summary was found. |
| Reliable roster completeness even after retry | The exporter blocks bundle creation for incomplete membership. The current bundle cannot transfer a failed roster for isolated review. |
| A verified purchase type, even for a vacant second place | Size may be derived from a class name. No provenance field distinguishes a derived size from a verified source value. |
| Per-field status for age, RSS and both adapted-needs fields | Version 2 adds text statuses for Special Needs and Notes only. A blank legacy cell cannot prove the source was successfully read. |

## Bookings and slot selection

| Evidence and key | Capture and desktop destination | Verification, fallback and responsibility |
|---|---|---|
| Required identity, per student, class and staff member | List and detail IDs become Student ID, Class ID and Staff ID. Pairings reference those IDs. Preserve digit strings including leading zeroes. | Desktop checks IDs. Operator resolves missing or conflicting identities at source. Names and family links cannot repair membership. |
| Required current enrollment, per class and swimmer | Current class roster pages become active links. Desktop groups distinct swimmer IDs by class within a slot. Archived links go to history. | Current exporter checks inner page totals and duplicates. Operator must capture all relevant outer list pages in a fresh buffer. A drop or withdrawal is not attendance. Verify the full active roster before accepting empty or partial classes. |
| Required fixed group | One or two distinct enrolled swimmers constitute the indivisible booking. | Multi-slot detection currently rejects active links outside exported classes. The approved workflow filters active links by selected Class IDs, summarizes excluded records and handles invalid IDs separately. Archived history follows its own scope. |
| Purchased type, per class | Owner confirms source Size 1 means private and 2 means semi-private even when one place is empty. Open describes vacancies. | Desktop preserves size but does not populate booking_type for the continuity tie-break or reports. Include missing or invalid occupied sizes in the grouped retry. If unresolved, preserve the group, flag Unknown and continue without private preference. |
| Zero size, per class | Check Size against the complete active roster by Class ID. | Show verified empty zero-size classes as excluded in the import summary. They consume no capacity and do not count as unassigned. Flag active enrollment for manual review. |
| Required weekday, start and end in local time, program, location | Class Days, times, Cat 1 and Location become class fields. Current slot detection accepts one weekday and exactly 30 minutes for RSS. | Multi-day strings are currently blocked. The approved target assigns one instructor across the listed weekdays for the same fixed booking, term, time and confirmed pool. Verify each day's eligibility and conflicts. Source fallbacks can derive times from labels. Location is preserved but does not allocate shifts. |
| Duration, per booking | Current validation rejects intervals other than 30 minutes. An end time inferred by the exporter can obscure the original discrepancy. | Preserve the source times and identify derived values. The [approved correction](matching-spec.md#provisional-duration-correction) requires a credible start, a visible before-and-after notice, a local override and renewed conflict checks. |
| RSS category, per class | Slot selection compares the trimmed, case-folded Cat 1 with `RSS`, `Ready Set Swim` or `Ready, Set, Swim!`. | The approved rule normalizes punctuation, spacing and capitalization across the full label. Confirm unfamiliar variants once and reuse verified names locally. Substring matches alone are insufficient. |
| Registration window and term, per class | Start Date and End Date normalize to dates. Session becomes a trimmed label. Selection uses the first matching weekday in the window, end date, term and start time. | No stable term ID in the contract. A recurring window is not a dated lesson. Split distinct terms and overlapping windows. Do not infer a term from export time. Missing period or term blocks automatic grouping. |
| Optional existing assignment, per class | Class instructor IDs supply Keep/Reassign. Current roster links can legitimately omit instructors. | On disagreement, flag the discrepancy and use Classes. If that instructor is outside the confirmed pool, automatically reassign within the pool. The conflicting active link confers no preference. |

## Swimmer and staff evidence

| Evidence and key | Capture and desktop destination | Verification, fallback and responsibility |
|---|---|---|
| Required current RSS, per swimmer and booking | Student skills grid to Skill Level. The local exporter reads the first entry on page one. Desktop accepts a single RSS 1–12 value. Slot review checks current evidence against the booking. | The current desktop checks class names for conflicts only. The approved rules distinguish complete, empty and failed captures. After one failed retry, use a single explicit booked RSS level provisionally and flag the failure. Otherwise require staff confirmation for unresolved cases. |
| Required age, per swimmer and lesson date | List or roster can supply DOB and Age. Student conversion parses years or years and months, then retains age only. The current editor accepts years. | The [approved rule](matching-spec.md#age-across-recurring-lessons) uses DOB on each applicable date and combines all qualification requirements across the series. If DOB is missing, use valid supplied age provisionally and flag it. Preserve precision and reference date when available. |
| Adapted status, per swimmer | The current importer uses Special Needs text and capture status. It holds unknown requirements. The approved workflow needs independent evidence for both fields. | Retry a failed read once in the exporter. Flag persistent failure as **Data capture failed**. Without affirmative evidence, incomplete capture leaves the swimmer's status unknown and restricts matching to adapted-qualified instructors as a precaution. Only two verified blanks establish no requirement from these fields. |
| General swimmer notes, deferred | The current solver can still derive instructor exclusions from note text. | The approved target ignores general notes and counts throughout matching. Failed capture requires no action. Keep independently confirmed restrictions and adapted teaching checks separate. |
| Optional personality, per swimmer | Manager supplies external assessments. Match automatically by unique Student ID. If absent, suggest candidates by name and DOB for staff confirmation. | Flag unresolved links. Never override a conflicting ID by name. Swimmers without confirmed assessments retain equal coverage priority and zero compatibility weight. |
| Saved swimmer assessment, per Student ID | Approved target stores confirmed assessments in local SQLite with assessment date when known and a separate last update date. | Reuse by exact ID on later imports. Staff can review, update or remove the assessment. Never persist suggested links as confirmed. |
| Assessment updates, per confirmed Student ID | Compare assessment dates. Skip duplicates and highlight automatically applied newer assessments in the import summary. | Keep the current version for older imports or unresolved conflicts. Flag conflicting values with missing or equal dates. Retain previous versions for review and restoration. |
| Assessment age | Use the recorded assessment date for version comparison. | No automatic expiration, reminders or scoring changes based on age. |
| Assessment removal | Deactivate by default and use Unknown while retaining restorable versions. | Explicitly confirmed permanent deletion removes the assessment and its history from the local assessment store. |
| Required availability, per staff ID | Owner confirms the selected staff list applies across the chosen slots. The five-column staff payload conveys identity and role only. | Manager confirms the pool before generation. Split selections when pools differ. Active status alone cannot confirm availability. |
| Enriched profile updates, per staff ID | Compare each imported value against its saved SQLite field. | Fill gaps, preserve values against blank imports and review conflicts individually or in bulk. Apply the more restrictive permission until resolved. See [profile updates](matching-spec.md#updating-saved-instructor-profiles). |
| Instructor personality, per staff ID | External primary and secondary color and style IDs join reference tables. Standalone staff conversion recognizes enriched columns. | Flag incomplete profiles. Keep qualified instructors eligible without a partial or default compatibility score. |
| Instructor permissions, per staff ID | External baby, adult and adapted flags describe permissions. | Preserve the five-column bundle and supply enriched profiles separately. Flag unknown permissions for review. Keep instructors eligible wherever all required capabilities are confirmed. Neither a default marker nor a certificate name establishes permission. |

### Age boundary and owner decision

Preserve age precision. When DOB is unavailable and the possible age range
crosses a qualification threshold on any applicable lesson date, require
the corresponding capability and flag the uncertainty for review.

For comparable evidence on the same date, prefer valid DOB and flag
disagreements. If eligibility differs, combine the baby and adult
requirements indicated by either source until staff resolve the conflict.
If both sources are unusable after one retry, leave age unknown, require
both capabilities and flag any unverifiable pair age difference.

Under 2.5 years requires baby capability. Exactly 2.5 does not. Age 18 and
above requires adult capability. Check both swimmers independently. A missing
age is never zero. The present data path cannot independently validate the
age on each occurrence from DOB.

The owner authorized existing semi-private bookings over two years apart to
remain eligible with a slot-specific review flag. Exactly two years needs no
flag. The [matching specification](matching-spec.md#mandatory-checks-for-every-assignment-path)
records the target. Current loader, partial roster and final checks still use
the old age hold. A gap over one RSS level remains disqualifying.

## History and equal claims

| Evidence | Route and verification | Consequence |
|---|---|---|
| Active enrollment | Active student and class IDs form the current roster. | Never use as a past lesson. A proposal saved by the solver is not teaching evidence either. |
| Archived link | Class history and drop lists supply student, instructor, class and term. Both generated history CSV and database paths preserve enrollment evidence. | No lesson count or automatic familiarity benefit. Verify coverage and changes separately. Missing records cannot establish a break. |
| Dated actual or scheduled lesson | Separate [history input](teaching-history.md) requires a local slot start, evidence type and regular or cover role. Deduplicate each measure by swimmer and start. | No such event fields in the inspected bundles. Operator must verify attendance, instructor and substitutes together. Conflicts require review. Never multiply term length by schedule frequency. |
| Regular changes and missed terms | Confirmed regular change starts a new count. Cover does not reset it. One verified missed term preserves the relationship, two end it. | No reliable derivation from archived links. Require dated evidence. An unavailable history source permits matching without a continuity claim. |
| Equal-priority shortage | A common nonempty session label and stable booking IDs determine the reproducible order. The fixed-slot worker uses a draw based on IDs alone when terms are missing or mixed. | Different from automatic grouping. The provisional draw requires separate review before finalization. No preference from missing assessments or input order. Manager confirmation of term identity remains open. |

## Verification boundary

Synthetic checks exercise the versioned bundle, roster, CSV and database
history, worker, review and reports. Reversing booking order across fresh
workers preserved the draw for common, absent and conflicting terms.
Separate synthetic probes reproduced the multi-day block, out-of-scope
active-link rejection and missing booking type conversion.

The [one-slot pilot](#one-slot-read-only-verification) used a prepared input.
It did not verify direct import of all original files, grouped recovery,
or a full account's historical attendance. Do not equate missing data with
zero or extend a single-slot observation to the whole account. Keep
operational material in the private pilot location.

Source boundaries are [bundle validation](../backend/jackrabbit_bundle.py),
[conversion](../backend/csv_import.py), [slot selection](../backend/services/slot_selection.py),
[review](../backend/services/slot_review.py), [roster](../backend/jackrabbit_roster.py),
[history](../backend/history_reduction.py) and [storage](../backend/db.py).
