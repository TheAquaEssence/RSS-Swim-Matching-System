# Product contract: instructor assignment for one time slot

Updated 8 September 2026 following reconciliation of the development archive,
the release candidate, and the product owner's clarified requirements.

This document defines the intended release behavior. Implementation status is
explicit below; a requirement written here is not a claim that it already works.
Older audits and prototype specifications do not override this contract.

## Purpose and terminology

### Subsequent owner clarification: integration changes

The following requirements were confirmed after the generated-versus-Jackrabbit
comparison. They supersede earlier restrictions below where they conflict.
Synthetic tests now cover them in the source app:
[saved instructor pool](../backend/tests/test_selected_profiles.py),
[history sources](../backend/tests/test_history_sources.py),
[Special Needs conversion](../backend/tests/test_student_normalization.py) and
[Unknown swimmer type](../backend/tests/test_generate_non_response_flag.py).
Real Jackrabbit export verification remains open in
[#18](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/18),
and packaged verification in
[#14](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/14).

- Staff import the available-instructor list for the slot. The app fills matching
  profiles from its existing database by stable instructor ID; Jackrabbit need
  not supply those profiles. Stored profiles do not establish availability.
- Teaching history must offer explicit CSV, selected database history, and no-history
  choices. Generation uses just the chosen source. Do not mix sources silently
  or automatically save proposals as
  teaching history. Preserve supplied counts when importing history into storage.
- For Jackrabbit's descriptive Special Needs field, nonblank text means adapted
  teaching is required and a confirmed blank means no recorded special needs.
  Preserve the description separately from instructor-request Notes. Absent or
  failed field capture remains unknown; internal boolean inputs keep their meaning.
- Unknown swimmer type remains acceptable. Exporter capture of current RSS level,
  actual request notes, and stable booked-group membership belongs to the separate
  exporter project. The app validates supplied data and never invents groups or levels.

The sections below retain implementation details and prior decision history.
The confirmed input rules above govern current runs.

Aqua Essence assigns available instructors to already booked private and
semi-private swimmer groups for one 30-minute time slot. It does not decide
when swimmers attend, create pairs, or build instructor shifts.

A **run** processes the supplied class roster for that single time slot. A
**roster row** identifies one fixed individual or pair needing one instructor.
This distinguishes the operator's class/time-slot batch from the individual
lesson groups represented by rows; it does not introduce multi-slot scheduling.
The approximately 1,800-swimmer weekly workload is business context, not the
number of swimmers competing for instructors in one run.

## Confirmed release decisions

- The roster supplies booked swimmers and existing pairs. Preserve roster row
  IDs, swimmer IDs, group membership, and scheduled time through all outputs.
- For existing instructor assignments, show the affected groups and ask whether
  to keep or reassign them before matching. Kept assignments must still satisfy
  qualifications and capacity. This is implemented at generation: imports retain
  existing identities for review, and source files remain unchanged. Conflicting
  multiple instructors on one group require correction or Reassign.
- The supplied instructor file is the available teaching pool for this slot.
  Availability and active participation are established upstream. Do not add
  shift scheduling or an availability-discovery service.
- Each instructor may teach at most one roster row in the run. Each group
  receives at most one instructor. Do not split a pair to fill spare capacity.
- Hard qualifications and pairing constraints take priority over continuity,
  notes, and scores. Continuity never authorizes an unsafe assignment.
- Preserve an eligible previous teaching relationship before optimizing the
  remaining assignments for compatibility. Notes excluding an instructor can
  block continuity. Existing continuity rules process private claims first,
  prioritize larger supplied session counts among individual claims, and
  preserve pair continuity when both swimmers share the previous instructor.
- Insufficient qualified capacity is a valid partial-result outcome. Explain
  which groups remain without instructors; do not hide or remove their bookings.
- Staff review the generated proposal and its flags, confidence, CSV, and PDF.
  No automatic writeback to Jackrabbit is part of this release.
- Keep the current local Windows architecture: Electron, FastAPI, Python
  CP-SAT in an isolated worker, SQLite, local reference data, jobs, and logs.

## Safety and input validation

The current four constraints remain:

1. One individual or fixed pair per instructor in the slot.
2. A group containing an adapted swimmer needs an adapted-capable instructor.
3. Swimmers under 2.5 years require baby qualification; swimmers aged 18 or
   older require adult qualification. Check both members of a pair.
4. Paired swimmers differ by at most one RSS level and two years of age.

The archive assumed valid inputs and balanced file sizes. The release must
validate IDs, references, group membership, data ranges, and the supported
single-slot scope at the boundary. This does not mean scheduling availability
itself. An upstream guarantee is not a reason to silently accept corrupted data.

The owner confirmed partial matching for missing required information: match
unaffected bookings, leave affected bookings unassigned, and flag the specific
missing information for optional manager review and correction. Preserve those
bookings in results and exports. If either member of a fixed pair is affected,
keep the entire pair together and unassigned. Instructors with unresolved
required capabilities must not receive assignments; continue with the usable
pool and explain any resulting unassigned bookings.

The fixed-roster worker now partitions missing swimmer/profile information
before strict loading and retains affected groups in review output. The manager
can edit current-run swimmer profiles; the non-RSS level model remains outstanding.
This does not authorize unsafe assignments,
guessing identities, or splitting/regrouping pairs. Rejection of malformed files
or known hard-constraint violations remains unchanged; missing-information
handling is distinct from accepting an invalid pair. A valid but understaffed
roster likewise returns safe assignments and explicit unstaffed groups.

Do not hardcode the prototype generator's seven-to-nine-instructor range or
require equal numbers of instructors and groups. Those were fixture assumptions.
Unused instructors and unstaffed groups must be represented honestly.

## Input contract and remaining format decision

**8 September scope clarification:** swimmer profiles remain part of the
imported CSV for now. A persistent swimmer database and cross-run profile reuse
are deferred until the company clarifies profile requirements. The existing
current-run CSV editor does not establish a permanent swimmer registry. Missing
swimmer type uses Non-Response / Unknown and a review flag; it does not block
matching. Notes are optional.

Instructors discovered through class records may lack matching profiles. Their
identity alone must not create qualifications or scoring traits; incomplete
instructors stay excluded with a completion warning. Do not treat removing all
class-based identity supplementation as an approved requirement.

Non-RSS baby-program levels are set aside pending clarification with the company.
Do not invent numeric RSS levels or treat resolving that model as the next task.

Swimmer types come from survey information, managed by the RSS program manager.
The final app must let the manager enter, save and update each swimmer's type.
Associate that information with the swimmer's stable ID within the run.
Automatic reuse across runs is deferred under the fresh-run decision below.
Until supplied, retain the existing Non-Response / Unknown
type and review flag. This confirms the need for manager entry; survey sending,
survey hosting and automatic response integration have not been requested as
app features. **Edit swimmers** now supports current-run names, age, RSS level,
type, adapted-needs flag and notes. Saving selects a new internal source copy;
it does not modify the original import or generated results. Rerun matching to
use corrections. New imports do not reuse these edits. Adding missing swimmer
records or editing enrollment membership is not part of this panel.

Owner clarification: use the RSS level the swimmer is currently learning
(completed RSS 3 and now learning RSS 4 means level 4). Determining that current
record from multiple or incomplete Jackrabbit skill records remains import work;
do not automatically add one to a completed level.

Instructors enter their baby/adult/adapted teaching capabilities in the app's
instructor panel. These app-owned fields, rather than an inferred Jackrabbit
certificate mapping, supply the matching permissions. No additional manager
approval workflow is required by this decision. The existing instructor editor
has the three capability fields; this source check does not certify its complete
save/import workflow.

The subsequent [exporter source review](jackrabbit-data-map.md) establishes that
the version-1 bundle can carry stable student/class enrollment links, including
unassigned bookings. This is richer than the standalone spreadsheet samples
below. The app now
[converts active links into fixed rosters](../backend/tests/test_jackrabbit_roster.py)
separately from history. Subsequent live inspection confirmed skill,
notes, needs and certification field structures. Their mapping and completeness
remain unresolved; do not equate blank capture with absent source data.

The intended operator inputs are a class roster CSV and an available-instructors
CSV. Matching also requires each swimmer's age, RSS level, swimmer type, relevant
needs/notes, and optional historical teaching relationship. Rankings and lookup
tables remain application reference resources.

**Format decision pending:** whether the class CSV embeds those swimmer profile
fields or refers to separately stored/imported profiles. The current candidate
requires a separate `swimmers.csv`; do not claim that arbitrary two-file input
already works. Keep the existing internal ID-based relation while designing the
adapter, and preserve string IDs, including leading zeroes.

Local Jackrabbit exports were inspected on 7 September using headers and
aggregate coverage only. The class CSVs contain class/slot metadata but no
swimmer roster/profile columns. The student CSV supplies student IDs, names,
age/DOB and current class labels, but its Skill Level column is empty and Notes
contains counts rather than note text. Swimmer type is absent; Special Needs is
present but sparsely populated. Missing values must not be treated as verified
negative answers. RSS class-label inference covers only part of the sample.

The accompanying class/student Excel exports likewise separate booking metadata
from student profiles. Their class labels link uniquely within this sample,
but stable student/class IDs are absent. This is not evidence that name-based
links are safe across all exports. Blank instructor cells in the class workbook
match the confirmed workflow. The local staff workbook includes profile and
qualification columns; their presence does not establish that Jackrabbit's
standard export supplies them or that their values were verified.

The remaining format work is to combine booking membership with student profiles
without changing groups, supply stable IDs and missing RSS levels, and establish
where swimmer type, relevant needs and actual notes are maintained. The two-file
operator workflow remains the target; these raw exports do not already provide
that complete input contract.

The existing fixed-roster internal representation uses `class_id`,
`day_of_week`, `start_time`, `end_time`, `swimmer_1_id`, and optional
`swimmer_2_id`, plus `instructor_id`, which is blank or holds an existing
assignment for the Keep/Reassign choice. It is not a newly imposed operator CSV
format.

## Scoring, confidence, and history

**History and recovery.** Each run takes a CSV, explicit database session IDs
or no history. Empty database selections mean no history. New class selections
clear the prior choice. A bundle offers only its own archived relationships.
Database sessions require fresh selection after generating or reopening the app.
Legacy requests without a source use only a selected file or empty history.

Restoring the latest completed run's results after reopening the app is approved
work, now implemented through an atomic pointer to the latest successful job.
Missing, invalid or expired results are not recovered. Recovery is for
viewing/exporting those results; it must not
turn them into teaching history or apply them to a new run. Release verification
remains required after the outstanding workflow implementation work.

Each Jackrabbit export is a fresh run, including a newer export for the same
slot. Do not merge registered swimmers/fixed groups into a previous run or
automatically reuse previous run assignments or completion data. Saving and
reusing information from past runs is deferred. This supersedes the proposed
cross-run swimmer-data retention requirement. It does not authorize deleting
existing stored data or removing the instructor panel. Instructor-profile
persistence is current behavior, not a general run-history feature.

Teaching history remains separate from saved matching results. Generation and
recovery never create teaching records. The run manifest records source,
selected session IDs, origins, file hashes and effective configuration.
Only instructors in the selected pool are available for fixed rosters.

Preserve the shared ranking scorer, current primary/secondary trait weighting,
DIA handling, pair harmonic mean, and note boosts unless a specific policy
change is approved. Staff can add and rename colors and teaching styles, then
reorder preferences for each swimmer type. Editor saves, matching and
explainability require exactly one rank for each configured swimmer type and
item, with ranks 1 through the number of items. Compatibility points and
normalization use those counts. Color, style and swimmer-type IDs are strings
and retain leading zeroes.

The optional `retired` column in the color and style lookup CSVs stores
`1` for retired values. A missing column or blank field keeps a value active.
Retirement preserves the ID, existing picks, ranking positions and scoring
dimensions. New swimmer types list retired entries last by default. Staff
can reorder active entries only. Profile edits and imports may retain a
retired ID in the same field but cannot assign it anew. Frozen results use
their own reference snapshot. The editors refuse deletion before writing.
Permanent deletion requires a separate check for references or explicit
confirmation of a displayed reference list.

The owner confirmed that captains have baby, adult and
adapted teaching capabilities. Enabling Captain in the instructor panel
intentionally enables all three capability fields. The solver enforces those
fields as usual; National Lifeguard certification alone does not establish them.

Compatibility measures trait fit. Confidence is a heuristic review signal;
it is not a calibrated probability. Do not confuse a confidence warning with
an eligibility threshold on compatibility.

**Policy confirmed on 7 September:** legal matches below 50/100 remain eligible
for automatic assignment and receive the `compatibility_below_50` review flag.
Exactly 50 does not trigger this flag. The production default assignment floor
is zero; qualification and fixed-pair constraints remain mandatory. This review
flag is separate from confidence. Existing explicit solver threshold overrides
remain available to internal callers, but are not the default release policy.

**Repeated picks, approved 18 December 2026.** Each colour and style
compatibility component stays within 0–100. Scores for two different picks are
unchanged. With two picks of the same colour or style, the component is bounded
to that range. For example, swimmer type `1` with colour picks `4` and `4` and
style picks `3` and `6` now scores `3.85` instead of `−3.30`, so the booking can
be staffed at the default zero floor. Hard constraints and instructor
qualifications are unchanged.

The archive supplies at most one historical instructor per swimmer and defines
`num_sessions` as consecutive sessions. The release's multi-session database
must be reduced to a consistent continuity input. A raw count grouped by session
label is not equivalent to consecutive sessions. Recency/tie/fallback semantics
need a documented implementation before claiming complete multi-term support.

Confirmed history fallback: if the current run's supplied history names different
instructors for a swimmer without a reliable session order, skip continuity for
that swimmer, flag `ambiguous_teaching_history`, and continue compatibility
matching. Same-instructor records reduce to one relationship while preserving
the supplied `num_sessions`: counts across distinct selected sessions are summed,
and exact duplicate rows are counted once. They are not reset to one. Continuity
still prioritizes larger counts; this does not establish chronological order or
prove that the selected sessions were consecutive.
Only explicitly selected stored history feeds a new run. Fresh-import
history isolation is implemented; full chronological streak support remains
outside the current count-based continuity behavior.

Selected reference files are now copied into each job's `reference_inputs`
directory under canonical names, with original paths and SHA-256 hashes recorded
in its manifest. Matching and XAI use those copies. Invalid explicit selections
fail rather than falling back to similarly named files in another directory.
The dashboard displays the compatibility score recorded at matching time. For
older runs, it labels the score breakdown as recalculated with the current
rules, even if the totals agree. If recalculation fails, the dashboard shows
the selected assignment's available recorded details and a recovery message.
Instructor comparisons use the current rules for all instructors and identify
those scores as comparisons.

XAI alternatives check both pair members, explicit qualifications, note exclusions
and instructor capacity. Pair comparison scores use the harmonic mean. Blocked
comparisons remain visible with reasons and are not presented as available
replacements. These are compatibility comparisons, not recomputed global solver
solutions or saved assignment changes.

Human review is established. An in-app reassignment editor and a Finalize action
are **proposals**, not already approved requirements. Automatic saving of trial
runs to date-labelled teaching history has been removed; existing history is
not deleted or reclassified by this change.

## Archive versus release: discrepancy register

| Topic | Development archive | Release candidate / resolution |
|---|---|---|
| Direction of assignment | Class template has instructor IDs; swimmer columns are blank | Owner explicitly reverses this: keep swimmer rosters fixed and fill instructor assignments. |
| Scale | One slot now; whole day/week later | Retain one slot. Earlier release-review suggestions for weekly orchestration are deferred. |
| Availability | All supplied instructors are available | Retain upstream availability; the app does not make shifts. |
| Inputs | Separate classes, swimmers, instructors, and optional history | Target two operator files; profile transport still needs resolution. Existing three-file support is transitional. |
| Input trust | Pair validity and balanced counts assumed | Retain release validation and partial staffing results. Never silently repair group membership. |
| Continuity | Highest matching priority after safety; private claims and consecutive-session tiebreaks | Preserve the policy. Correct stale release text about qualification overrides. |
| History | One previous instructor per swimmer | One source per run with explicit session selection and unordered count reduction. |
| Pair creation | Main sections say pairs predetermined; stretch-goal prose inconsistently calls pairing a byproduct | Owner confirms no pair creation/rearrangement. |
| Scoring cutoff | Low-confidence output may be flagged/omitted | Owner confirmed legal compatibility scores below 50 are assigned and flagged for review. |
| Confidence | Five heuristic signals proposed | Use four signals for review: base by assignment method, weaker pair member, dispute, and limited choice. |
| Staff review | Spreadsheet/PDF review and manual adjustments | Review/export remains in scope; saved in-app overrides/finalization need an explicit decision. |
| Technical stack | Experimental algorithms and early launch/data assumptions | Keep sole CP-SAT/FastAPI production path and Electron packaging. Do not restore discontinued implementations. |
| IDs | Integer relations | Preserve release string IDs and leading zeroes required by imports. |
| Swimmer profiles | One type; secondary type described as future, inconsistently assumed later | Keep one type; questionnaire design and secondary-type scoring are deferred. |
| Adapted-needs source | Describes the needs flag as derived from diagnosis text in notes | Current internal loader consumes an explicit boolean; import handles exported needs data. Preserve explicit verified input; do not assume notes parsing establishes a diagnosis. |
| Missing survey data | Seven swimmer types described | Release includes Non-Response / Unknown (canonical ID 8), with review flags. Preserve that fallback and document it accurately. |

## Import and export behavior

- Bundle import turns active enrollment links into `swimmer_1_id` /
  `swimmer_2_id` groups and deduplicates membership across instructor-linked
  rows. Only archived links reach the teaching-history importer.
- A class without active links stays as an empty roster row with an import
  warning. The app never assigns arbitrary students to it.
- Import rejects conflicting class metadata, repeated membership across
  classes, invalid enrollment swimmer IDs, groups larger than two and mixed or
  invalid slots, before changing the selected sources.
- Missing age in bundle imports stays blank; it does not become zero.
- Unassigned rows keep their swimmer IDs in the filled CSV.
- Export never copies an explicit class assignment to another row. The
  instructor-only fallback applies only to legacy matches without class IDs
  and a unique mapping on both sides.
  [Export tests](../solvers/python_cpsat/engine/tests/test_explainability.py).

## Implementation status and remaining work

The fixed-roster boundary, one-slot validation, continuity then compatibility
matching, history reduction, the low-score flag, reference snapshots and result
recovery are in the source app. Still open:

- **Pending decisions:** the two-file profile format; saved in-app overrides or
  finalization, added only after their semantics are agreed; non-RSS
  baby-program levels.
- **Not built:** chronological or consecutive-session history support.
- **Integration to confirm:** that the upstream instructor file represents the
  available pool (it may still contain exporter or class-supplemented
  identities), and real export verification
  ([#18](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/18)).
- **Review and UI:** generation status
  ([#19](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/19)),
  workflow indicator
  ([#13](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/13)),
  and booking identity and readable result tables
  ([#21](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/21)).
- **Release acceptance:** synthetic end-to-end roster workflow, output identity
  reconciliation, full tests, packaged renderer workflow, and clean-machine
  installer/upgrade/shutdown checks on the exact release candidate
  ([#14](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/14),
  [#27](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/27)).

Each step must report actual verification. Documentation alone does not close
an implementation gap. Do not use the earlier weekly workload proposal as a
gate for this single-slot release.
