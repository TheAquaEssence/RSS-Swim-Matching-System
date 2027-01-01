# Architecture and Release Decisions

> **23 December 2026 · Owner decision pending manager review.** The
> [current matching specification](matching-spec.md#decision-29--suspend-swimmer-levels-pending-manager-review)
> supersedes earlier RSS requirements below. Skip skill capture and level
> checks. Keep fixed private and semi-private swim lessons together, review
> age gaps over two years and check both swimmers’ teaching requirements.
> [Identify RSS](matching-spec.md#identifying-rss-bookings) from CAT 1 or,
> when blank, the class title. Review conflicting or missing evidence per booking.

This file records current decisions transferred from dated audits and plans.
Change a decision here only with an explicit reviewed rationale.

## Returning swimmers before coverage — 31 December 2026

The owner set these working rules while the aquatics manager is away. They
are owner decisions awaiting the manager's confirmation. The software does
not apply them yet.

- Keep a swimmer with their most recent regular-term instructor, even when
  another booking stays open. Show staff the possible swap. This reverses
  the earlier order, which put coverage first.
- Protection lasts 12 months from their last regular class together. This
  replaces the one-term grace period.
- Otherwise prefer the past instructor with the most lessons, after coverage.
- Ignore summer camps and summer classes completely.
- Count dated past classes as estimated lessons. Undated links still give
  no credit.
- Show instructor request notes to staff and let them block an instructor.
  The app never interprets notes.

See the [authoritative order](matching-spec.md#decision-16--authoritative-order-for-each-slot).

## Confirmed history outranks enrollment links — 23 December 2026

The owner approved this clarification. Unverified enrollment links stay stored
and visible for review. They give no lesson credit or familiarity and never
invalidate a swimmer's confirmed history, whatever term or instructor they name.
Conflicts between confirmed records keep their existing rules. See
[Decision 33](matching-spec.md#decision-33--shared-teaching-history).

## Phase 8 data decisions — 22 December 2026

The [matching specification](matching-spec.md) records the approved
target, including [one retry pass per export](matching-spec.md#one-retry-pass-per-export)
and [unknown booking types](matching-spec.md#booking-type-and-size).
These decisions supersede older targets where they differ. For example,
existing semi-private age gaps above two years require review and general
notes are deferred. Replacing a staff-verified teaching count requires
individual confirmation, even during a bulk update. The [field map](jackrabbit-field-verification.md)
records observed evidence. The [gap assessment](matching-implementation-gaps.md)
distinguishes implemented behavior from these changes.

## Consolidated matching target — 20 December 2026

Use the [matching specification](matching-spec.md) for the next build.
The [implementation gap analysis](matching-implementation-gaps.md)
identifies where the current software differs. Earlier entries remain
as a record of their original scope. The owner selected the following
changes to support a single workflow and make disputed results reviewable.

- Use one confirmed pool across selected slots. The dated availability
  file belongs to the existing pilot.
- Preserve mandatory eligibility and valid locks. Maximize swimmer
  coverage before continuity (reversed on 31 December 2026). Compare the strongest relationships first
  and use private booking priority only on tied claims.
- Apply the approved fairness and familiarity limits. Exclude unknown
  assessments from scoring. Replace visible numerical confidence with
  compatibility, reasons and review flags.
- For equally entitled bookings without a common registration term, use
  a reproducible draw based on stable booking IDs. The owner approved
  a visible warning and required acknowledgement before finalization to
  avoid consistently favoring lower IDs. Keep the term-based draw when
  the term is known.
- Isolate identifiable invalid bookings without relaxing pair rules.
  Finalize independent slots. Defer saved draft management and built-in
  comparison. Complete both required migrations after functionality.

These are owner decisions. Operational follow-ups with the aquatics
manager remain separate from implementation status.

## Minimum-cost flow for fixed slots — 22 December 2026

The owner moved the solver migration ahead of the frontend redesign. Fixed
slots now use [minimum-cost flow](CP_SAT_specification.md#minimum-cost-flow)
by default. The matching policy is unchanged. CP-SAT remains in the source as
the comparison baseline and rollback, and still runs the legacy per-swimmer
CLI. This supersedes the statements below that CP-SAT is the running solver.
A packaged Windows run is still required before release.

## Workflow first — 19 December 2026

The owner prioritised a working Jackrabbit import, valid assignment and clear
export for staff. Use the [comparison checklist and three manager questions](workflow-review.md)
for the next pilot. The longer register below preserves future work.
The manager supplies the available instructors. The app does not need to
discover availability in Jackrabbit.

After that baseline, the owner prioritised the frontend redesign and replacing
CP-SAT with minimum-cost flow. This updates the earlier exploratory direction
in D5 and D6. CP-SAT remains the running solver pending implementation and
comparison. No change to eligibility or scoring policy is implied.

## Colour and style scoring — 18 December 2026

The owner approved bounding each compatibility component to 0–100. Scores for
two different picks are unchanged. Repeated picks of the same colour or style
now stay within 0–100 for that component. A booking previously left unassigned
because the score fell below zero can now be staffed. For swimmer type `1`,
colour picks `4` and `4` and style picks `3` and `6` yield `3.85`, up from
`−3.30`. Hard constraints and instructor qualifications are unchanged.

The explainability dashboard shows the compatibility score recorded at matching
time. For older runs, the dashboard labels the breakdown as recalculated with
the current rules, even when the totals agree. What-if comparisons use the
current scoring rules for all instructors in the comparison.

## Owner clarification — 8 September 2026

### Subsequent integration clarification

The owner has since confirmed an imported available-instructor list enriched by
saved app profiles, an explicit CSV/database/none teaching-history choice, and
source-specific Jackrabbit Special Needs text semantics. The app now offers all
three history modes. Database session IDs are scoped to a single run. Descriptive needs must remain separate from instructor-request Notes.
Unknown swimmer types remain valid. Implementation scope, acceptance criteria,
dependencies, and verification limits live in individual GitHub issues:
[student conversion #15](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/15),
[instructor profiles #16](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/16),
[history selection #17](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/17),
and [roster readiness #18](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/18).

These decisions supersede earlier blank-assignment and immediate profile-model
assumptions below:

- Existing assignments require a keep/reassign choice before matching, subject
  to qualifications and capacity. The choice UI is implemented before generation.
- Multiple slots must be identified in an alert and block all matching.
- A class-discovered instructor identity may lack a usable profile; require
  profile completion for eligibility, without inventing traits or qualifications.
- Fresh runs use their supplied historical pairings for continuity; old stored
  history or previous selections must not silently carry forward. Updating
  historical pairings from run results is deferred.
- Swimmer profiles remain in the imported CSV; permanent swimmer storage is
  deferred. Unknown swimmer types permit matching and receive a review flag.
- Non-RSS baby levels await company clarification and are set aside for now.
- Recovering the latest completed result after reopening is implemented using
  an atomic last-successful-job pointer, distinct from continuity history.
- Complete outstanding workflow work before release acceptance testing.

## Slot availability and saved profiles

For fixed rosters, the selected instructor file establishes availability for
one slot. In database mode its IDs select saved profiles. A missing record
requires completion even if the selection includes traits. A class-only
identity remains available for editing and excluded from matching. Full-profile
CSV mode uses the selected file independently of the database.

An instructor needs a name, four traits and explicit baby, adult and adapted
teaching qualifications. A blank or unreadable value is unknown. The app keeps
it blank, shows it as Not set and names the gap in Matching and both instructor
editors. There is no default profile, and defaults cannot establish eligibility.
Machine CSVs require explicit capability values. In the human spreadsheet format, X means yes, blank means no and a
question mark means confirmation is still required. A fresh identity import
leaves existing profiles intact.

## Matching scope — clarified 7 September 2026

The product owner confirmed one time slot per run, fixed booked individuals
and pairs, blank instructor assignments, and an upstream-selected available
instructor pool. The app fills instructor assignments, preserving the roster.
This supersedes the archive's instructor-first class template and any proposal
to require weekly scheduling for this release. See the [product contract](product-contract.md)
for the rationale, remaining format/policy decisions, and implementation status.

The owner also confirmed that legal matches below 50/100 compatibility should
remain assignable and be flagged for review. The default assignment floor is
zero, and `compatibility_below_50` marks assigned scores strictly below 50.
This does not relax qualifications or change the separate confidence heuristic.

## Product and licensing

Each Jackrabbit export starts a fresh run; newer exports do not update or merge
into prior runs. Saving/reusing past-run information is deferred. Generated
assignments must not automatically become teaching history. This does not
authorize deleting existing stored data.

For missing required information, the owner confirmed partial matching:
unaffected bookings proceed; affected bookings remain unassigned and are flagged
with the missing information. Manager review/correction is optional. Fixed pairs
remain intact, including when only one member has missing information.

A known age or level violation is not missing information. It still blocks the
run.

Status: this record described partial matching as still needing implementation
on 15 December 2026. Synthetic [partial-run](../backend/tests/test_partial_run.py)
and [roster validation](../backend/tests/test_roster_validation.py) tests now
verify both behaviors in the source app. Verification with a real Jackrabbit
export remains open in
[#18](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/18).

Swimmer-type information is collected by survey and managed by the RSS program
manager. The final app must support entering and updating swimmer types and
associate them with the current run. Cross-run reuse is deferred. Survey delivery and automatic response
integration are not currently required app features.

The owner confirmed that captains have baby, adult and adapted teaching
capabilities. Enabling Captain intentionally enables all three in the instructor
panel; this is expected behavior, not a defect.

Input-source clarification: matching uses the swimmer's currently learned RSS
level. Instructors enter baby/adult/adapted capabilities through the existing
instructor panel; Jackrabbit certificates are not mapped to those permissions
for this release. No additional manager approval stage was requested.

- Version 1 supports Windows desktop packaging.
- The project is licensed under MIT and is intended for a sanitized public
  repository.
- The original development repository remains the historical archive and stays
  private permanently, because its history contains real data. The public
  repository started from a reviewed clean tree without that history.

## Runtime architecture

- Electron is the sole staff interface. It packages and manages the renderer
  and Python backend. Browser access is reserved for source development and tests.
- FastAPI is the sole backend.
- Python OR-Tools is the sole production solver library. Fixed slots use
  [minimum-cost flow](#minimum-cost-flow-for-fixed-slots--22-december-2026).
  Solver plugins are not a product requirement, so solver selection and
  discovery were removed.
- The solver entry is fixed at `solvers/python_cpsat/solver_wrapper.py`. It
  remains an isolated subprocess for timeout and crash containment.
  `SOLVERS_DIR` is only a test seam.
- Automatic application updates are deferred until after the first release.

## Data and upgrades

- Operational data is private and never ships in repositories or installers.
  Do not commit it in any form, including encrypted files.
- The client receives the real dataset once, over a private channel separate
  from the installer, and imports it into the local database.
- Installed-mode writes stay under `%LOCALAPPDATA%\AquaEssence` for the current
  Windows account, or one absolute folder set by IT at deployment (owner decision,
  23 December 2026). A blocked folder stops startup without a fallback. Data in
  earlier locations is reported and left for a manual move. The first work PC
  uses a one-user installation and starts empty, with no backup arrangement. See
  [work PC setup](work-pc-setup.md#agreed-setup).
- Existing user databases survive compatible upgrades through ordered,
  transactional SQLite migrations. A newer unsupported schema is rejected
  without modification.
- Application-owned job directories expire after 30 days and logs after 14
  days by default. User-selected source files and exports outside application
  data are never automatically deleted.

## Integrations

- The Jackrabbit Exporter is a separately versioned repository and integrates
  with Aqua Essence through reviewed CSV contracts only.

## Release posture

- Public releases may ship unsigned until code-signing capability is available
  (owner decision, 17 December 2026). Their release notes must say that the
  installer is unsigned and that Windows SmartScreen can warn about or block it.
  Signing is tracked in
  [#82](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/82).
- Public releases require clean-machine install/uninstall validation, privacy
  review, matching tag/application versions, and published SHA-256 checksums.
  The [release workflow](versioning.md) checks the versions and publishes the
  checksums. The privacy review stays blocked until
  [#77](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/77) closes.
- Automatic updates and code signing do not block internal validation. Public
  release notes must state the status of both.
- Publication waits for approval in a protected `release` environment (owner
  decision, 17 December 2026). Any repository collaborator may approve, including
  the person who started the release, after checking the exact installer built
  by that run against the
  [#14](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/14)
  acceptance checks. A rebuilt installer needs a new approval. Only approvers may
  create release tags. See
  [#35](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/35).
## Current-run swimmer completion

The manager can edit swimmer names, age, current RSS level, survey type,
adapted-needs status and notes for the selected run. IDs and booked groups remain
fixed. Saves select a new source copy; new imports start fresh and do not reuse
these edits. Existing generated results remain unchanged until matching runs
again. Non-RSS levels and missing enrollment/identity repair remain unresolved.

Fixed-roster inputs must establish one common day and a 30-minute time interval.
Mixed or incomplete schedule metadata is rejected before generation, since it
cannot establish the supported single-slot scope.
## Unordered teaching history and effective references

The owner confirmed that conflicting instructors in unordered history should
disable continuity only for the affected swimmer and produce a review flag.
The current rules for history counts, reference snapshots and alternative
comparisons are in the
[product contract](product-contract.md#scoring-confidence-and-history).
An earlier forced session count of one was an unintended priority change and
has been removed.

## Confidence margin — decided 17 December 2026

Confidence does not include a margin between the chosen instructor and the
next-best alternative. Production matches never supplied those scores, so the
bonus was always zero. A computed margin would have lifted some matches above
the review threshold and reduced staff review. The
[product decision register](#product-decision-register--agreed-18-december-2026)
removes the staffing, dispute and pair-weakness deductions and adds an
**Insufficient information** state. The current four-signal code stays in place
until that redesign is implemented. Revisiting the margin needs a new decision. See
[#12](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/12).

## Local data deletion — decided 17 December 2026

After the first release, the app will offer one action, Clear run files. It
deletes converted imports, edited swimmer copies and job folders inside the
app-data directory, including the current run's files. It keeps the database,
settings, logs and resource copies. Removing all local application state stays
a manual step in the
[privacy guide](privacy-and-data-retention.md#deleting-operational-data).
Original inputs and saved reports outside app data are never deleted, and
nothing is deleted automatically beyond the existing job and log retention.
The action requires confirmation, is refused while a job runs, touches only
known app-created names inside app data and never follows links. It is
ordinary deletion, not secure erasure. See
[#30](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/30) and
[#98](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/98).

## Product decision register — agreed 18 December 2026

This is the proposed product baseline for the next planning round. The current
[product contract](product-contract.md), [matching rules](matching-process-rules-and-guidelines.md)
and code govern production until each change is implemented and verified.
Hard constraints HC-1–4 still apply to every assignment. The register cannot
authorize an invalid assignment. Phase 1 work comes first.

### Agreed

**Confidence and review bands**

- [A1, A2] Explain qualification shortages, availability shortages and
  assignment restrictions across the whole booking. Assess adapted coverage
  together with other coverage evidence and avoid duplicate penalties.
  See [#92](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/92).
- [A3, A3.1a, A3.1b, A3.1c, A3.1d, A3.1e.1, A3.1e.2] Use
  action-oriented confidence bands and separate review indicators. Show when staff kept an
  assignment. Show individual concerns for pairs and compatibility warnings
  for full continuity. Distinguish a genuine dispute from unavailability.
  Coverage flags can elevate review when warranted.
- Remove the automatic kept score, margin bonus, extra pair-weakness penalty,
  staffing deduction and dispute deduction. Exclude preference adjustments
  from personality confidence. See [#12](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/12).

Approved confidence formula. Partial continuity awaits confirmation [A3.1c.1],
and the calculation approach awaits technical verification [A3.1f].

| Circumstance | Confidence |
| --- | --- |
| Verified full continuity | 90 |
| Individual compatibility | 50% colour + 50% teaching style |
| Existing pair | Harmonic mean of individual compatibility |
| Partial continuity | Combined personality compatibility |
| Explicitly kept assignment | Same applicable evidence rules |
| Insufficient personality evidence without verified full continuity | Insufficient information |
| Unassigned | No numerical confidence |

[A3, A4, A6] Use these approved review bands consistently across relevant
screens and reports. Preserve historical scores and approvals. Independent flags
can elevate review. Acknowledging a flag cannot authorize an invalid assignment.
See [#95](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/95).

| Confidence | Default review status |
| --- | --- |
| 70–100 | Routine |
| 50–<70 | Review recommended |
| 0–<50 | Priority review |
| Insufficient information | Review recommended |
| Unassigned | Action required |

**Review workflow**

- [A3.2a] Track assignment status and review priority independently. Present
  Locked, Suggested, Review and Unassigned.
- [A3.2b, A3.2c] Protect locks until staff explicitly unlock them. Preview
  regeneration conflicts and revalidate the combined result. Support draft
  exports, guided finalization, bulk acceptance and acknowledgement of valid
  partial results.
- [A3.2d.1, A3.2d.2] Autosave independent local drafts and recover the last
  saved state. Protect finalized versions and their original snapshots. Allow
  one editable revision draft per review and revalidate affected assignments.
  Keep saved reviews separate from teaching history.
- [A5, A6] Show up to three actionable alternatives by default. Expand
  eligibility details and preview reassignment effects. Consolidate related
  concerns and show the highest flag severity: Information, Review, Priority
  review or Action required.

**Day and week matching**

- [B2, B3, B4] Use a common processing pipeline for Jackrabbit bundles and standalone
  CSVs. Allow back-to-back assignments when supplied availability permits.
  Skip overlapping intervals, preserve affected bookings and continue
  independent slots. Keep each match within one fixed 30-minute slot.
  See [#18](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/18)
  and [#53](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/53).
- [B8, B9, B12] Isolate failures and show live progress and recovery options.
  Regenerate only the explicitly selected scope and preserve unaffected or
  previously successful results. Provide operational filters and summaries
  with separate booking and swimmer counts.

**Settings, privacy and retention**

- [C1, C2] Retire reference values and preserve their existing relationships.
  Control permanent deletion. Use stable internal IDs independent of display
  names and order. See [#94](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/94).
- [C4] Carry forward the approved post-first-release Clear run files decision.
  See [#30](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/30).
- [C6] Make diagnostic file logging optional, warn about reduced troubleshooting
  information when disabled, and allow an approved storage location.
  See [#52](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/52).

**Release and long-term development**

- [D3] Remain unsigned for now, subject to deployment requirements. The public
  release privacy gate still applies. See
  [#82](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/82)
  and [#77](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/77).
- [D5, D6] Pilot React in the instructor editor and use the evidence to decide
  whether to expand it. Keep CP-SAT as the sole production solver and evaluate
  alternatives experimentally. See
  [#50](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/50)
  and [#51](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/51).
  The separate maintenance benchmark keeps its existing limits. See
  [#46](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/46).

### Needs aquatics manager or organisation confirmation

For the current pilot, use the [shortlist](workflow-review.md#three-questions-for-the-manager).
The remaining proposals are recorded for later review. Use the **Questions for the aquatics
manager** process to record operational questions and what each answer unblocks.
See [triage labels](agents/triage-labels.md).

**Continuity and optimisation**

- [A3.1c.1] Recognize partial continuity with coverage and individual safeguards.
- [A3.3a, A3.3b, A3.3c] Remove unconditional private-first priority. Compare the
  strongest historical relationship first, then the second strongest. Resolve
  equivalent continuity claims across the whole slot.
- [A3.3c.2a, A3.3c.2d] Allow bounded compatibility reductions for meaningful
  fairness improvements. Weight the pair harmonic mean by two in optimisation.
- [A3.3d, A3.3e, A3.3f] At equivalent coverage, stronger partial claims can outrank
  weaker full claims. Prefer full continuity on equal claims. Protect the
  eligible full-continuity baseline. Offer coverage-improving alternatives and
  require explicit approval before adopting one. Use the proposed priorities below.

**Teaching history**

- [A3.4a, A3.4b, A3.4c] Give the most recent verified regular instructor the primary
  claim. Measure the current uninterrupted relationship using consistent,
  verified evidence. Consider historical familiarity before neutral
  tie-breaking and show familiar alternatives.
- [A3.4d, A3.4e] Preserve continuity through ordinary absences, scheduled breaks
  and temporary substitutions. Treat verified enrolment interruptions as
  historical familiarity. Recognize confirmed permanent replacements.

**Adapted needs and instructor requests**

- [A3.5a, A3.5b] Adapted eligibility stays mandatory in every assignment
  method, including Keep and continuity. Awaiting confirmation: a way for staff
  to review continuity discrepancies and correct verified inputs.
  Use Required, Not required and Unknown with approved source-specific mappings.
- [A3.6a, A3.6b] Have staff confirm structured requests before activation.
  Provide optional interpretation assistance. The proposed categories are
  Preferred, Strongly preferred, Prefer to avoid, Excluded and Required
  instructor. Existing mandatory exclusions stay protected.
- [A3.6c, A3.6d, A3.6e] Preserve continuity by default, enforce confirmed exclusions
  across the booking and escalate significant conflicting preferences.
  Count each member's preferences independently. Optimise flexible avoidance,
  strong preference and ordinary preference in that order within the shared
  fairness tolerance.
- [A3.6f, A3.6g, A3.6h] Resolve instructor identity using stable IDs, allow optional
  confirmed aliases and require confirmation for ambiguity. Start with
  booking- and review-scoped requests. Use separate report profiles,
  purpose-based visibility and access controls informed by IT.

**Day and week matching**

- [B1] For the weekly pilot, the product owner selected a separate dated
  availability file with start and end times. Staff identities and existing
  assignments are insufficient evidence. See the [pilot guide](jackrabbit-exporter.md#weekly-pilot-with-dated-availability).
- [B5, B6, B7] Offer batch Keep/Reassign with slot and booking overrides. Preview
  field-specific swimmer corrections and revalidate affected bookings. Share
  the selected history within a compatible batch with explicit exceptions.
- [B11] Provide chronological consolidated reports, individual slot and day
  exports, and ZIP downloads.

**Settings, privacy and retention**

- [C3] Control reference administration with validation, impact previews and
  appropriate authorization.
- [C7] Preserve three-state adapted requirements. Treat failed or missing
  capture as unknown and ask staff to resolve missing mandatory information.
- [A3.2d.3, C5] Recommend purpose-based review retention, protection for active
  review dependencies, expiry warnings and controlled deletion. Editable drafts
  and finalized reviews are future features. The organisation must decide
  whether to extend the lifetime of supporting job files or keep review
  snapshots within the existing cleanup policy.

The existing [Data and upgrades](#data-and-upgrades) guarantee remains in force.
Jobs expire after 30 days and diagnostic logs after 14 days by default.
No new retention period, extension or automatic deletion is authorized.

| Data | Proposed treatment |
| --- | --- |
| Existing generated jobs | Current 30-day default |
| Diagnostic logs | Current 14-day default |
| Unfinished drafts | 30 days from meaningful activity, provisional |
| Finalized reviews | 30 days from the applicable operational milestone, provisional |
| Unreferenced temporary files | Seven days, provisional |
| Instructor profiles and teaching history | Separate organisational policy |
| External exports | Organisation-managed |

**Release and long-term development**

- [D2] Use an organisation-owned and funded signing identity with delegated
  developer access if adopted. See
  [#82](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/82).
- [D4] Have the aquatics manager conduct operator review with support and
  defined responsibilities from the development team. See
  [#31](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/31).

### Needs technical verification or benchmarking

**Confidence and review bands**

- [A3.1f] Verify direct personality-based confidence, the verified continuity
  exception and the treatment of incomplete evidence.

**Continuity and optimisation**

- [A3.3c.1, A7, A8] Verify reproducible outcomes across supported environments
  and neutral tie-breaking using stable identifiers for equivalent outcomes.
- [A3.3c.2b, A3.3c.2c] Benchmark minimising squared individual shortfalls
  below 50, then the number of weak assessments. Test a provisional tolerance
  of 2% or five aggregate compatibility points, whichever is smaller.

**Teaching history**

- [A3.4f, A3.4g] Verify the evidence available for historical recommendations.
  Require explicit confirmation, allow manual customisation, isolate uncertain
  claims and allow optional clarification. Verify what the exporter actually
  supplies about counts, chronology, substitutions and enrolment gaps.
  See [#18](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/18).

**Day and week matching**

- [B10] Verify layered validation that rejects only the affected scope when
  safely isolatable. Verify complete booking capture, string IDs, times and
  fixed membership before relying on batch automation. Also verify current RSS
  level and age, successful needs capture, request text, and any availability
  ranges used. Document fallbacks for missing exporter capabilities.
- [B13, B14] Benchmark one operational week initially at 1,800, 2,500 and
  5,000 synthetic swimmer-booking records. Verify progress and cancellation.
  Provisional targets are 2 seconds for an ordinary slot, 5 seconds for a busy
  slot, 30 seconds for a day and 2 minutes for a week, each as an upper bound.

**Release and long-term development**

- [D1] The proposed amendment makes independent approval the default and
  documents exceptional self-approval. Verify that it preserves the exact tested
  artifacts and checksums. The current [release policy](#release-posture)
  remains in force until the amendment is implemented and verified.
  See [#35](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/35)
  and [PR #100](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/pull/100).

Confirm deployment and testing conditions with IT, including supported Windows
systems, hardware, workstation access, installation permissions, loopback and
worker restrictions, storage and signing requirements. Confirm who can access
sensitive reports, how data is backed up and disposed of, whether reviews need
access across workstations, and whether local operator acceptance testing can
be authorized. Use synthetic fixtures in development.
See [#52](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/52).

### Proposed target matching priorities [A3.3f]

The order awaits policy confirmation and the mathematical formulation awaits
technical verification. Every alternative must independently satisfy mandatory
constraints and preserve valid, explicitly protected staff decisions.

| Priority | Objective |
| --- | --- |
| P0 | Enforce qualifications, identity, availability, capacity, fixed bookings and approved restrictions. |
| P1 | Honour valid explicit staff protections. |
| P2 | Establish the eligible full-continuity baseline. |
| P3 | Resolve stronger historical claims, including qualifying partial continuity. |
| P4 | Maximise swimmer coverage within approved continuity protections. |
| P5 | Preserve remaining historical continuity opportunities. |
| P6 | Establish maximum swimmer-count-weighted compatibility. |
| P7 | Minimise squared individual shortfalls within the approved tolerance. |
| P8 | Minimise remaining weak individual assessments. |
| P9 | Optimise flexible avoidance, strong preferences and ordinary preferences in that order. |
| P10 | Maximise remaining weighted compatibility. |
| P11 | Preserve verified historical familiarity among equivalent outcomes. |
| P12 | Apply deterministic final tie-breaking. |
| P13 | Validate the combined result and generate explanations. |
| P14 | Calculate and present authorized coverage-improving alternatives. |

### Open policy conflicts

Each conflict below is unresolved. The proposed resolutions await the authority
listed for each.

- **Continuity versus adapted capability [A3.5a].** Adapted eligibility stays
  mandatory (HC-1–4) and is not open. Open: how discrepancies are flagged and
  resolved. Authority is the aquatics manager.
- **Private-first versus historical priority [A3.3a, A3.3b].** Compare
  relationships by strength without automatic private priority. Authority is
  the aquatics manager.
- **Strongest relationship versus multiple relationships [A3.3b].** Compare the
  strongest relationship first, then additional relationships. Authority is
  the aquatics manager.
- **Continuity versus swimmer coverage [A3.3e].** Offer a continuity-first
  proposal and an alternative for manager approval. Authority is the aquatics
  manager.
- **Cumulative versus current history [A3.4a, A3.4b].** Use the most recent
  regular instructor and consecutive evidence. The aquatics manager decides
  policy and the exporter maintainers verify the available evidence.
- **Manual interpretation of parent notes versus automatic parsing [A3.6a].**
  Use human-confirmed structured requests. Authority is the aquatics manager.
- **Existing `avoid` exclusions versus flexible avoidance [A3.6b, A3.6c].**
  Preserve existing exclusions until explicitly reclassified. Authority is the
  aquatics manager.
- **Existing preference bonuses versus bounded optimisation [A3.6d].** Replace
  bonuses after policy approval and benchmarking. The aquatics manager
  approves policy and the development team verifies the approach.
- **Current one-slot contract versus batch matching [B1–B4].** Match independent
  30-minute slots within a batch. Authority is the product owner.
- **Existing result recovery versus editable drafts [A3.2d.1, A3.2d.2].**
  Extend persistence with recovery guarantees. Authority is shared by the
  development team and the organisation.
- **Existing cleanup versus active review dependencies [A3.2d.3, C4, C5].**
  Keep referenced information through approved expiry. The organisation must
  decide between extending supporting job lifetimes and keeping review
  snapshots within existing cleanup. Current retention governs.
- **Existing self-approval versus independent approval [D1].** Use independent
  approval by default and document exceptional self-approval. Authority is
  the repository maintainers.
