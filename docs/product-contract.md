# Product contract: instructor assignment for one time slot

Updated 8 September 2026 following reconciliation of the development archive,
the release candidate, and the product owner's clarified requirements.

This document defines the intended release behavior. Implementation status is
explicit below; a requirement written here is not a claim that it already works.
Older audits and prototype specifications do not override this contract.

## Purpose and terminology

### Subsequent owner clarification: planned integration changes

The following requirements were confirmed after the generated-versus-Jackrabbit
comparison. Implementation is tracked in individual
[GitHub issues](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues). These
supersede earlier restrictions below where they conflict; runtime implementation
has not changed merely because this clarification is recorded.

- Staff import the available-instructor list for the slot. The app fills matching
  profiles from its existing database by stable instructor ID; Jackrabbit need
  not supply those profiles. Stored profiles do not establish availability.
- Teaching history must offer explicit CSV, selected database history, and no-history
  choices. The earlier file-only restriction is superseded as a target requirement.
  Current generation still reads only its selected file; database selection needs
  implementation. Do not mix sources silently or automatically save proposals as
  teaching history. Preserve supplied counts when importing history into storage.
- For Jackrabbit's descriptive Special Needs field, nonblank text means adapted
  teaching is required and a confirmed blank means no recorded special needs.
  Preserve the description separately from instructor-request Notes. Absent or
  failed field capture remains unknown; internal boolean inputs keep their meaning.
- Unknown swimmer type remains acceptable. Exporter capture of current RSS level,
  actual request notes, and stable booked-group membership belongs to the separate
  exporter project. The app validates supplied data and never invents groups or levels.

The sections below retain current implementation details and prior decision
history. In particular, file-only continuity and blank-needs handling describe
the current candidate, not the revised target.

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
  prioritize larger consecutive-session counts among individual claims, and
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
below. The immediate integration gap is converting active links into fixed
rosters separately from history. Subsequent live inspection confirmed skill,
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
`swimmer_2_id`, with a blank `instructor_id`. It is the implementation starting
point, not a newly imposed operator CSV format.

## Scoring, confidence, and history

**8 September history and recovery decision:** old stored teaching history and
previous-run history selections must not silently influence a fresh run. The
historical-pairings input supplied for the current run remains the basis for
continuity; continuity itself is not being removed. Updating historical pairings
from generated runs is a future feature, not current scope. Full enforcement of
this fresh-run history boundary now uses only the selected historical-pairings
file. Bundle imports select a new file from their archived links, including an
empty file when no history is supplied. Database session selections are ignored.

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

Jackrabbit teaching history is distinct from saved matching runs. Generated
assignments must not automatically become teaching history. Generation now reads
only the history file selected for this run, never database session selections.
Changing the class source clears the previous history file selection; a new
bundle selects only its own archived links. Generation no longer saves
trial assignments to teaching history, and fixed-roster runs restrict saved
instructor profiles to IDs in the selected pool.

Preserve the shared ranking scorer, current primary/secondary trait weighting,
DIA handling, pair harmonic mean, and note boosts unless a specific policy
change is approved. The owner confirmed that captains have baby, adult and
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
Existing stored history is not deleted and does not feed new runs. Fresh-import
history isolation is implemented; full chronological streak support remains
outside the current count-based continuity behavior.

Selected reference files are now copied into each job's `reference_inputs`
directory under canonical names, with original paths and SHA-256 hashes recorded
in its manifest. Matching and XAI use those copies. Invalid explicit selections
fail rather than falling back to similarly named files in another directory.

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
| History | One previous instructor per swimmer | Database supports multiple terms but solver input is inconsistent; integration fix required. |
| Pair creation | Main sections say pairs predetermined; stretch-goal prose inconsistently calls pairing a byproduct | Owner confirms no pair creation/rearrangement. |
| Scoring cutoff | Low-confidence output may be flagged/omitted | Owner confirmed legal compatibility scores below 50 are assigned and flagged for review. |
| Confidence | Five heuristic signals proposed | Margin fields are missing from production matches; documentation must distinguish formula from implemented evidence. |
| Staff review | Spreadsheet/PDF review and manual adjustments | Review/export remains in scope; saved in-app overrides/finalization need an explicit decision. |
| Technical stack | Experimental algorithms and early launch/data assumptions | Keep sole CP-SAT/FastAPI production path and Electron packaging. Do not restore discontinued implementations. |
| IDs | Integer relations | Preserve release string IDs and leading zeroes required by imports. |
| Swimmer profiles | One type; secondary type described as future, inconsistently assumed later | Keep one type; questionnaire design and secondary-type scoring are deferred. |
| Adapted-needs source | Describes the needs flag as derived from diagnosis text in notes | Current internal loader consumes an explicit boolean; import handles exported needs data. Preserve explicit verified input; do not assume notes parsing establishes a diagnosis. |
| Expandable rankings | Claims additional teaching styles require only CSV edits | Current scoring normalization assumes four colors and six styles. Additional dimensions require a deliberate scorer/validation change; they are not a release feature. |
| Missing survey data | Seven swimmer types described | Release includes Non-Response / Unknown (canonical ID 8), with review flags. Preserve that fallback and document it accurately. |

## Implementation sequence

1. **Documentation reconciliation:** link this contract from README, user manual,
   architecture/decisions, and developer instructions; correct stale safety claims.
2. **Export identity:** ensure class-scoped matches cannot be copied into other
   rows through instructor fallback. Add regression tests before changing it.
3. **Fixed-roster boundary:** validate one slot, blank instructor assignments,
   unique swimmer membership, and immutable groups; preserve unstaffed rosters.
   Adapt the two-file input after the profile format decision.
4. **Matching and history:** run continuity then compatibility against the supplied
   instructor pool; fix multi-session reduction, draft/history separation, and
   same-day overwrite. Apply the confirmed low-score assignment/review policy.
5. **Effective inputs and recovery:** honor selected ranking paths, snapshot job
   inputs, recover results after restart, and surface persistence failures.
6. **Review and UI:** accurate flags/eligibility for both swimmers, readable
   progress/errors, labels, and class identity. Add saved overrides/finalization
   only after their semantics are agreed.
7. **Release acceptance:** synthetic end-to-end roster workflow, output identity
   reconciliation, full tests, packaged renderer workflow, and clean-machine
   installer/upgrade/shutdown checks on the exact release candidate.

Each step must report actual verification. Documentation alone does not close
an implementation gap. Do not use the earlier weekly workload proposal as a
gate for this single-slot release.

## Work started on 7 September

The first roster import batch now converts active enrollment links into explicit
`swimmer_1_id` / `swimmer_2_id` groups, clears imported instructor assignments,
deduplicates membership across instructor-linked rows, and passes only archived
links to the teaching-history importer. Classes without active links remain
empty fixed-roster rows with import warnings rather than triggering arbitrary
student assignment. Conflicting class metadata, repeated membership across
classes, invalid enrollment swimmer IDs and oversized groups are rejected.
Unassigned fixed-roster CSV rows retain their swimmer IDs.

The next batch adds fixed-roster instructor-pool isolation and partial matching
for missing age, level, needs, names, swimmer records, membership and instructor
profiles. Affected pairs remain intact and unassigned with missing-information
details in JSON/CSV/PDF review output. Incomplete instructors are excluded with
warnings. Missing age in bundle imports remains blank rather than becoming zero.
Trial runs no longer become teaching history automatically.

The third batch validates that all roster rows have one common day and time,
with valid start/end times exactly 30 minutes apart. Bundle imports reject mixed
or invalid slots before changing selected sources; generation also validates
standalone fixed-roster files, and the worker repeats the check. Missing or
ambiguous schedule metadata must be corrected before the slot can be established.
Swimmer-profile entry is implemented with stale-view and generation-in-progress
guards, immutable source copies, and atomic selection persistence.

Non-RSS representation remains deferred. Fresh imports replace the selected
history file, and selecting a standalone class file clears previous history.
The selected
pool may still contain exporter/class-supplemented identities; confirming that
the upstream file represents the available pool remains an integration task.

Documentation now distinguishes the confirmed contract from the transitional
implementation. The first export fix restricts instructor-only fallback to
legacy matches without class IDs and a unique mapping on both sides. Explicit
class assignments cannot be redirected to another row. Regression cases cover
duplicate class rows and a mismatched explicit class ID. This does not yet
complete preservation of unstaffed roster fields or the two-file adapter.
