# Matching implementation gap analysis

> **23 December 2026 · Owner decision pending manager review.** The
> [current matching specification](matching-spec.md#decision-29--suspend-swimmer-levels-pending-manager-review)
> supersedes earlier RSS requirements below. Skip skill capture and level
> checks. Keep fixed private and semi-private swim lessons together, review
> age gaps over two years and check both swimmers’ teaching requirements.
> [Identify RSS](matching-spec.md#identifying-rss-bookings) from CAT 1 or,
> when blank, the class title. Review conflicting or missing evidence per booking.

## Desktop evidence and limits

The [owner decisions](matching-spec.md) define the target. The [field
verification](jackrabbit-field-verification.md) records the earlier source
inspection. Implementation work is tracked in [GitHub](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues).
The table describes source behavior exercised with synthetic inputs.

| Area | Desktop behavior | Verification boundary |
| --- | --- | --- |
| Capture and scope | [Handoff tests](../backend/tests/test_integrated_handoff.py) exercise legacy inputs and v3 evidence, retry summaries, exclusions, recurring bookings and held groups through CSV and PDF. | Reading retry outcomes does not prove the installed exporter attempted every page or recovered every failure. |
| Schedule and purchase | [Booking scope](../backend/tests/test_booking_scope.py) checks membership, size, weekday conflicts, RSS aliases and local time corrections. | A vacant seat cannot establish private purchase. Labels cannot establish a stable term ID. |
| Eligibility | [Age and level tests](../core/tests/test_eligibility_evidence.py) cover recurring dates, thresholds, candidate levels and conflicting evidence. [Review tests](../backend/tests/test_eligibility_review.py) exercise corrections. | Unknown age requires both age permissions. Incomplete support evidence requires adapted capability. General notes have no matching role. |
| Staffing | [Staff evidence](../backend/tests/test_staff_evidence.py) and [assignment sources](../backend/tests/test_assignment_sources.py) cover partial profiles, restrictive permissions and conflicting placements. | Staff must confirm availability. Directory membership and prior assignments do not supply a pool. |
| Saved evidence | [Assessments](../backend/tests/test_assessments.py), [run history](../backend/tests/test_history_runs.py) and [updates](../backend/tests/test_history_updates.py) exercise versioning, exclusive history selection and verified counts. | Enrollment and proposals establish no attendance. Substitutions, missed terms and actual teaching still require independent evidence. |
| Assignment and review | [Minimum-cost flow](CP_SAT_specification.md#minimum-cost-flow) is the default for fixed slots. [Import decisions](../backend/tests/test_import_decisions.py) distinguish warnings, holds and acknowledgements. | Exact ties may yield different equivalent alternatives. Source checks do not verify the packaged Windows app. |

The earlier prepared one-slot pilot did not validate direct import from an
installed extension. Live verification remains pending under
[#153](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/153).
No release or rollout follows from synthetic results.

## Working rules of 31 December 2026 · Built

| Target | Current software |
| --- | --- |
| [Protected instructors before coverage](matching-spec.md#decision-16--authoritative-order-for-each-slot) | Built. [Tests](../solvers/python_cpsat/engine/tests/test_slot_continuity.py) cover the acceptance examples and check both optimizers against every possible assignment. |
| [Backup with the most lessons](matching-spec.md#decisions-13-and-67--protected-instructors-backups-and-coverage) | Built. Past instructors without a lesson count keep the five-point familiarity preference. |
| [Twelve-month limit](matching-spec.md#decision-4--twelve-month-limit-31-december-2026) | Built. A lesson count without dates makes a backup, never a protected instructor. |
| [Dated past classes count](matching-spec.md#past-classes-as-history) | Built. [Tests](../backend/tests/test_past_classes.py) cover the estimates and both workflows. |
| [Possible swaps](matching-spec.md#possible-swaps) | Built. The open booking names the smallest swap and staff preview it before applying. |
| [Request notes and blocks](matching-spec.md#instructor-requests-and-blocks) | Built. [Tests](../backend/tests/test_instructor_blocks.py) cover both workflows, Keep, locks, undo, later imports and notes staying out of files and reports. |

## Earlier Phase 8 assessment · 22 December 2026

<details>
<summary>Historical findings before the desktop evidence changes</summary>

The [owner decisions](matching-spec.md) define the target. The
[field verification](jackrabbit-field-verification.md) distinguishes
Jackrabbit evidence from exporter and desktop behavior. This dated assessment
preceded the desktop changes summarized above. It covers the desktop at
`f63e768`, the separate uncommitted minimum-cost flow build used for the
pilot and the adjacent exporter's local source. No packaged release or
installed extension is implied.

**Readiness.** One scoped pilot reached the solver and all three reports
through a locally assembled input. The original files cannot yet make that
journey unattended. The main gaps are preserving source evidence, applying
the approved fallbacks consistently and reconciling saved data. Changing
the optimization algorithm cannot recover fields lost before matching.

### Exporter and import boundary

| Area | Current evidence | Gap and observable acceptance check |
|---|---|---|
| One retry pass per export | Exporter `content.js` reports failures during capture. Its `utils/csv_builder.js` blocks a bundle on failed membership. | No export-wide collection and reconciliation. [Retry once](matching-spec.md#one-retry-pass-per-export) after initial capture. Demonstrate one pass for multiple failed cells, shared reads, no retry for verified blanks, no cross-export leakage and no loss of successful cells. Failed membership must never appear as an empty class. |
| Evidence transfer | [Bundle validation](../backend/jackrabbit_bundle.py) enforces exact v1/v2 headers. V2 adds independent statuses for Notes and Special Needs. | Neither contract carries complete skill candidates, independent Disabilities status, retry results or per-field provenance for derived schedule and size. Coordinate exporter and desktop changes without silently changing existing formats. Older files cannot attest to successful reads. |
| RSS program | [Slot review](../backend/services/slot_selection.py) applies the [program rule](matching-spec.md#identifying-rss-bookings) to each booking. | Check title fallback and conflicts separately from legacy swimmer levels, which matching ignores. |
| Roster and scope | [Roster assembly](../backend/jackrabbit_roster.py) separates archived links. [Multi-slot detection](../backend/services/slot_selection.py) rejects outside active links. | Filter by selected string IDs, summarize exclusions and separate malformed links. After a failed roster retry, suggest placements for explicit confirmation only. Keep affected groups visible and let independent bookings proceed. |
| Purchased type | [Conversion](../backend/csv_import.py) derives booking_type from Size in every export format. The [solver](../solvers/python_cpsat/engine/fixed_class_workflow.py) checks an explicit private type. | Verify Size 1 and 2 through claims and reports, including a solo swimmer in a semi-private class. Unknown size after retry must flag without private priority. Zero with verified empty roster is excluded. Never award priority from a label-derived ratio alone. |
| Recurrence and program | [Slot validation](../core/roster_scope.py) accepts one weekday and 30 minutes. Category checks use a small fixed set of labels. | Recognize saved RSS aliases, match one recurring booking once and check all applicable dates and overlaps. Show source and adjusted times, allow correction and require acknowledgement before finalizing an automatic adjustment. |

### Matching and review

| Area | Current evidence | Gap and observable acceptance check |
|---|---|---|
| Age and pair validity | [Age checks](../core/age.py) account for age precision and lesson dates. | Combine teaching requirements for both members. Missing age requires both age capabilities. An age gap over two years raises a warning. |
| Adapted status | Only one descriptive field reaches the v2 check. [Partial roster](../solvers/python_cpsat/engine/partial_roster.py) holds an unknown requirement. | Verify both fields independently. Either populated field requires adapted capability. With incomplete evidence and neither affirmative, restrict the instructor pool without classifying the swimmer. Test a verified blank alongside a failed read. |
| Notes and assignment checks | [Keep](../backend/services/assignment_choice.py), [eligibility](../solvers/python_cpsat/engine/hard_constraints.py) and [fixed assignments](../solvers/python_cpsat/engine/fixed_class_workflow.py) still consult notes. | Verify identical Keep, scoring, alternatives, flags, regeneration and validation with blank, preference and exclusion text. Preserve independent structured restrictions. For inconsistent instructor IDs use Classes, flag the conflict and reassign when outside the supplied pool. |
| Instructor profiles | [Pool preparation](../backend/services/instructor_pool.py) selects saved or supplied profiles. Incomplete profiles can be excluded wholesale. | Merge by Staff ID and field, retain data against blanks, preserve explicit No and restrict disputed permissions. Unknown permissions block only affected bookings. Incomplete traits yield no compatibility score or priority change. |
| Swimmer assessments | [SQLite storage](../backend/db.py) has instructor and history tables. Jackrabbit conversion defaults swimmer type to Unknown. | No persistent assessment lifecycle. Verify exact-ID reuse, confirmed name/DOB suggestions, date conflict handling, version restoration, deactivation and explicitly confirmed deletion. No expiry or scoring penalty for Unknown. |
| Staff review and output | [Review actions](../backend/services/review_actions.py) and [reports](../backend/services/review_reports.py) support scoped review, corrections and CSV/PDF output. | Surface new evidence and reasons consistently across review and reports. Distinguish optional provisional warnings, mandatory time acknowledgement and blocking conflicts. Recheck changed facts without clearing unrelated review work. Keep sensitive text out of exports. |

### History and storage

- **Available.** [History reduction](../backend/history_reduction.py) separates
  archived enrollment, reported counts and dated events. SQLite indexes and
  duplicate checks exist. CSV and database paths agreed in the scoped pilot.
  Enrollment alone confers no lesson count or familiarity advantage.
  It never cancels confirmed lessons, as the
  [link tests](../backend/tests/test_unverified_links.py) verify.
- **Partial.** The [selector](../frontend/session_selector.js) starts with no
  history. The [weekly route](../backend/routers/weekly.py) supports database,
  CSV and none. SQLite should be the default with visible scope. A one-run
  CSV must neither fill gaps from SQLite nor update it without permission.
  The [single-slot bundle route](../backend/routers/jackrabbit_import.py)
  currently persists archived links during import. Distinguish this path
  from an explicit one-run override and verify the latter leaves storage unchanged.
- **Missing.** Conflicting counts can abort an import. Staff need individual
  and bulk resolution, protection of verified evidence and a selective save
  of manual history corrections at finalization. Preserve enrollment provenance
  separately from confirmed counts. Generated assignments never become history.
- **Verified boundary.** The reproducible shortage draw works for shared,
  missing and conflicting labels on an already valid slot. The automatic
  selector separately requires a reliable registration window and term.
  A stable source term ID and operational interpretation remain unverified.

### Verification limits

The pilot established a matching roster and successful report handoff for
one scope. It did not establish complete historical attendance, instructor
substitutions, regular-teacher changes, missed terms or separation of all
overlapping terms. Those source questions remain open. No lesson counts
can be inferred from enrollment frequency. The amended fallbacks have not
been exercised in a new live run. See [history evidence](teaching-history.md).

Synthetic checks on the flow worktree covered bundle and roster import,
student normalization, CSV conversion, shared qualifications, slot selection,
optimizer cutover, age boundaries and hard constraints. All 345 selected
tests passed. The exporter passed 53 tests and its syntax checks. They
verify existing behavior, including some rules the new decisions supersede.

</details>

## Historical baseline

<details>
<summary>Pre-implementation assessment and original test record</summary>

20 December 2026 · Local working tree based on `5c10f83`

The [consolidated specification](matching-spec.md) defines the target. This
review includes uncommitted changes and the untracked weekly pilot. It
describes source behavior, with a separate test record below. It makes
no claim about a packaged Windows build or live Jackrabbit records.

This is the pre-implementation baseline. For Phase 2 changes see
[teaching history](teaching-history.md) and the [fixed-slot model](CP_SAT_specification.md).

## What blocks a trustworthy result

1. **Slot selection and availability.** Staff cannot yet take an arbitrary
   set of slots from one export and confirm a single pool in one workflow.
2. **History evidence.** A registration label can stand in for a lesson
   count in the import path. A longer relationship cannot reliably win
   when its duration was lost before solving.
3. **Allocation order.** The solver reserves continuity before maximizing
   coverage. It can leave an adapted swimmer open even when moving one
   returning swimmer would staff both.
4. **Review and delivery.** Generated results, alternatives and downloads
   exist. They do not yet form a review that can apply and undo changes,
   protect locks, finalize individual slots and produce audience-specific
   reports.

## Source findings and acceptance checks

“Partial” means an existing path covers some cases. “Change” means current
behavior conflicts with the target. “Add” means the reviewed paths lack
the required end-to-end behavior. “Verify” requires evidence outside the
reviewed source. The final column describes checks to add or extend.

### Import and selection

| Target | Evidence in the working tree | Required difference and acceptance check |
| --- | --- | --- |
| Primary workflow, 30–31 · Change | [Weekly partitioning](../backend/weekly_pilot.py#L67) requires a Monday, dates, one location and timed availability. [Staging](../backend/services/weekly_matching.py#L16) marks overlaps for review. [Weekly UI](../frontend/weekly.js) is separate from the single-slot path. | Reuse slot staging with a confirmed shared pool, no mandatory availability CSV. Select arbitrary slots, recompute overlap against selected and retained results. Test consecutive slots, a staggered conflict, a different term on the same weekday, and standalone parity. |
| Stable bookings and RSS, 26, 29 · Partial | [Roster assembly](../backend/jackrabbit_roster.py) and [student conversion](../backend/csv_import.py#L345) consume supplied membership and explicit level columns. A single exported number cannot prove how Skills/Levels was resolved. | Preserve string IDs, active membership, program and booking type. Verify exporter evidence for one active level, completed-only records, duplicates, missing data and conflicting classes. Hold ambiguous or unsupported bookings visibly. A vacant semi-private place cannot establish private priority. |
| Keep and Reassign, 21, 32, 34 · Partial | [Assignment choices](../backend/services/assignment_choice.py#L14) validate kept assignments and apply a common choice. The [weekly runner](../backend/routers/weekly.py#L152) passes a batch choice. | Add preview and per-slot and per-booking overrides. Test a valid Keep, duplicate instructor conflict, ineligible second member and Reassign returning the same person without a lock. |
| History selection, 9–10, 33 · Change | [Bundle conversion](../backend/routers/jackrabbit_import.py#L181) writes a count of one per distinct swimmer, instructor and session label into the generated history CSV. [Database reduction](../backend/history_reduction.py#L51) sums supplied counts for one instructor and skips ambiguous instructors. Weekly staging offers CSV or none. | Trace CSV and database routes separately. Make all three sources selectable across the batch. Verify that three distinct lessons in one term count as three, a duplicate lesson counts once and a proposal never becomes history. Unordered instructors remain familiar without gaining continuity. |
| Failure isolation, 26 · Change | [Partial roster preparation](../solvers/python_cpsat/engine/partial_roster.py#L129) handles missing profiles but raises on known pair gaps. The [weekly service](../backend/services/weekly_matching.py#L38) catches some failures at slot scope. | Quarantine an identifiable invalid pair before strict solving. Preserve the pair and reason in outputs. Keep strict validation for every assigned group. Demonstrate that unrelated bookings still match and a corrupt file with unknowable membership still blocks import. |

### Assignment engine

| Target | Evidence in the working tree | Required difference and acceptance check |
| --- | --- | --- |
| Invariants · Partial | [Eligibility](../solvers/python_cpsat/engine/hard_constraints.py), [Keep validation](../backend/services/assignment_choice.py) and [combined validation](../solvers/python_cpsat/engine/fixed_class_workflow.py#L430) provide checks to retain. | Reuse the same rules for previews, manual application, regeneration and finalization. Reject a violation by either partner, a double booking or an exclusion in every path. |
| Coverage and continuity, 1–8, 16 · Change | [Solver orchestration](../solvers/python_cpsat/solver_wrapper.py#L250) reserves Keep, then continuity, then solves the remainder. [Continuity](../solvers/python_cpsat/engine/fixed_class_workflow.py#L94) processes individuals first and requires shared history for pairs. | Reserve valid locks and optimize other claims across the slot. Use the spec's adapted coverage counterexample, five approved claim examples and 20 versus 19 plus 18. Reverse input and partner order. Verify lost claims and reasons. |
| Scoring and missing assessments, 12–13, 17 · Change | [Pair scoring](../core/scoring/compatibility_scorer.py#L273) already uses a harmonic mean. The [fixed model](../solvers/python_cpsat/engine/fixed_class_workflow.py#L409) doubles coverage for pairs but counts their compatibility once. [Unknown type](../core/swimmer_types.py#L9) has real preference rankings. | Weight compatibility by assessed members only. Check both known, one missing, both missing, a measured zero and an entirely unassessed slot. Verify that the solver, alternatives, summary and reports agree. |
| Fairness and familiarity, 11, 14, 16 · Add | The [model objective](../solvers/python_cpsat/engine/fixed_class_workflow.py#L409) combines remaining coverage and aggregate score. No subsequent minimum-score or familiarity stage appears there. | Freeze higher priorities. Compare unrounded averages against one maximum, maximize the weakest assessed score and only then prefer qualifying familiarity. Test inclusive gaps of 2 and 5, just outside both limits, and no stacking. Explain each changed choice. |
| Shortages, 18–19 · Change | [Unassigned diagnostics](../solvers/python_cpsat/engine/unassigned_reasons.py) explain constraints. The remaining-roster objective can use compatibility to decide who sits out. | Choose equally entitled bookings before score optimization. Verify stable results after reordering, restart and removing an assessment. Explain the term-based decision and distinguish no eligible staff from no free eligible staff. |

### Review and reporting

| Target | Evidence in the working tree | Required difference and acceptance check |
| --- | --- | --- |
| Warnings, 15, 17 · Change | [Explanation flags](../solvers/python_cpsat/engine/phase3_explainability.py#L78) check the match score for the below-50 flag. The [dashboard](../frontend/xai_dashboard/templates/index.html#L114) and [PDF](../solvers/python_cpsat/engine/pdf_report.py#L191) display numerical confidence. | Remove visible confidence numbers. Show per-member scores and simultaneous warnings. Verify 95 and 45 gives 61.1 with priority review, 50 and 70 boundaries, and missing information alongside a weak partner. |
| Manual changes and locks, 20–21 · Add | [Alternatives](../frontend/xai_dashboard/what_if.py#L117) and the [review API](../backend/xai_router.py#L171) provide inspection. A preview alone does not apply or undo a reviewed result. | Preview affected bookings, reject invalid or stale changes, revalidate the entire proposal and apply or undo together. Confirm only staff-selected assignments lock automatically. Check a three-booking change and an alternative that would require unlocking. |
| Corrections, 23, 27–28 · Partial | [Current swimmer editor](../backend/routers/swimmers.py#L66) and [frontend](../frontend/swimmer_editor.js) support current-run corrections. | Add cross-slot field previews, explicit conflict selection and an outdated indicator. Test 30 changes in 12 slots, delayed regeneration, failed retry and preservation of unrelated acknowledgements. |
| Review lifecycle, 22–25 · Add | [Weekly workspace](../backend/routers/weekly.py) previews, runs, pauses and recovers outputs. These operations do not implement acceptance, selective acknowledgement or slot finalization. | Keep lock, issue severity, acknowledgement, freshness and finalization distinct. Test filtered bulk scope across pages, cancellation, renewed review after a score change and independent finalization of three eligible slots out of five. |
| Reports · Partial | [Single-slot downloads](../frontend/app.js#L161) and [weekly CSV endpoints](../backend/routers/weekly.py#L208) offer existing outputs. The combined CSV depends on generated slot files. | Build assignment, analysis and unassigned reports in CSV and PDF from the same reviewed results. Test both assignment layouts, leading zeroes, held and failed slots, draft and final labels, and reconciliation with on-screen totals. Verify an instructor receives only their own assignments and no restricted fields. |

## Evidence still needed

- Verify export pagination, membership, booking type, active level evidence,
  lesson identity and chronology across the exporter and both import paths.
  A class date range cannot establish attendance. Use only synthetic data
  unless a separate [authorized pilot](privacy-and-data-retention.md#authorized-operational-pilots)
  is approved. Record structural findings and aggregate counts only.
- If term identity is missing or ambiguous, the stable shortage tie-break
  needs a documented fallback. Do not infer chronology from file order.
  Check the actual source before defining that fallback.
- Ask the aquatics manager about unresolved level records, ambiguous needs text and
  permitted teaching accommodations. Keep accommodation exports disabled
  until confirmed. Substitutions, staggered starts and the grace period
  remain operational follow-ups.
- Comparison tooling, draft management and ZIP packaging are outside this
  milestone. A manual evaluation of one completed slot remains possible.

## Verification record

On Python 3.14.10 under Linux, 239 focused synthetic tests passed with no
skips and one Starlette TestClient deprecation warning about httpx. These
cover baseline behavior, including the dated weekly pilot. They do not
establish acceptance of the target changes. The full suite, desktop UI,
packaged Windows build and live data paths were not exercised.

Reproduce from the repository root in Bash with the project environment active.

```bash
export AQUA_APP_DATA_DIR="$(mktemp -d)"
python -m pytest -q -rs \
  backend/tests/test_{weekly_pilot,weekly_workspace,jackrabbit_bundle,jackrabbit_roster}.py \
  backend/tests/test_{history_sources,matching_trust,partial_run,synthetic_acceptance}.py \
  backend/tests/test_{swimmer_editor,generate_non_response_flag,run_lifecycle}.py \
  core/scoring/tests \
  solvers/python_cpsat/engine/tests/test_{pdf_report,hard_constraints,age_boundaries}.py
```

</details>
