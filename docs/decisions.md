# Architecture and Release Decisions

This file records current decisions transferred from dated audits and plans.
Change a decision here only with an explicit reviewed rationale.

## Colour and style scoring — 18 December 2026

The owner approved bounding each compatibility component to 0–100. Scores for
two different picks are unchanged. Repeated picks of the same colour or style
now stay within 0–100 for that component. A booking previously left unassigned
because the score fell below zero can now be staffed. For swimmer type `1`,
colour picks `4` and `4` and style picks `3` and `6` yield `3.85`, up from
`−3.30`. Hard constraints and instructor qualifications are unchanged.

The explainability dashboard shows the compatibility score recorded at matching
time. If the current rules produce a different score from the run's saved
inputs, the dashboard labels the recalculated breakdown. What-if comparisons
use the current scoring rules for all instructors in the comparison.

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
- Python OR-Tools CP-SAT is the sole production solver strategy for version 1.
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
- Installed-mode writes stay under the platform application-data directory.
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
the review threshold and reduced staff review. Confidence keeps four heuristic
signals: base by assignment method, weaker pair member, dispute, and limited
choice. The limited-choice penalty covers bookings with no eligible
alternative. Revisiting the margin needs a new decision. See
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
