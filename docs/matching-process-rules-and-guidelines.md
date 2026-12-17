# Matching rules for one slot

The [product contract](product-contract.md) governs requirements. See the
[glossary](../GLOSSARY.md) for booking, assignment and history terms and
the [manual](../USER_MANUAL.md) for staff actions.

## Roster and profiles

- Each row has a unique string `class_id`, a common day and 30-minute interval,
  `swimmer_1_id` and optionally `swimmer_2_id`. Preserve IDs including leading
  zeroes.
- The booked members of a class row define the group. The app requires these
  membership columns and clears swimmer-level `pair_id` before loading, so
  `pair_id` cannot change a booking. See
  [partial roster](../solvers/python_cpsat/engine/partial_roster.py).
- `pair_id` is a legacy field. It groups swimmers only outside the app: in the
  [legacy CLI](../solvers/python_cpsat/engine/main.py), and in a direct solver
  request that does not require a fixed roster and whose class file has neither
  membership column.
- The [Jackrabbit bundle](jackrabbit-exporter.md) needs active enrollment
  links. Class metadata alone cannot establish membership. The
  [source tests](../backend/tests/test_jackrabbit_roster.py) use synthetic
  inputs. Real exporter verification remains open in
  [#18](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/18).
- Block malformed files, duplicate membership and mixed slots.
- **Known invalid pair: the whole run is rejected.** **HC-4** allows at most one
  RSS level and two years of age difference. A known violation blocks generation
  even when another field is missing. See
  [roster validation](../backend/tests/test_roster_validation.py).
- **Missing information: only that booking waits.** The affected booking stays
  visible and unassigned. For example, if the second swimmer lacks a current RSS level,
  both stay together without an instructor while another complete booking can
  proceed. See [partial runs](../backend/tests/test_partial_run.py) and
  [roster validation](../backend/tests/test_roster_validation.py).
- An unknown survey type uses the configured Non-Response ranking and raises
  `non_response_swimmer_type`. See [type normalization](../core/swimmer_types.py).
  Unknown adapted needs require review. Keep descriptive needs separate from
  instructor requests. Use **Edit swimmers** and rerun to apply corrections.
- Only the supplied pool is available. Incomplete instructor profiles cannot
  receive assignments. See [profile decisions](decisions.md#slot-availability-and-saved-profiles)
  and the [reference ranking checks](../core/scoring/tests/test_ranking_loader.py).

## Verification status

- **Confirmed requirements:** the [product contract](product-contract.md) and
  [decisions](decisions.md#product-and-licensing).
- **Verified behavior:** what the synthetic tests linked in this guide cover.
- **Unresolved:** synthetic tests do not show that a real Jackrabbit export
  delivers complete bookings and fields. That check is open in
  [#18](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/18).

## Assignment order

In every phase, **HC-1** limits each instructor and each group to one assignment.
**HC-2** requires adapted qualification for any swimmer needing adapted teaching.
**HC-3** requires baby qualification below 2.5 years and adult qualification
from age 18. Check both members. Notes, history and scores cannot waive these
rules. The [fixed workflow](../solvers/python_cpsat/engine/fixed_class_workflow.py)
checks the combined proposal before success.

1. **Keep or Reassign.** Show existing assignments first. Keep reserves valid
   assignments. Unsafe choices require correction or Reassign. Cancellation
   leaves the source untouched. See [review tests](../backend/tests/test_run_lifecycle.py).
2. **Continuity.** Use only the selected CSV, selected database sessions or
   no history. [Reduction](../backend/history_reduction.py) sums counts for the
   same instructor across distinct sessions once per relationship and session.
   Conflicting counts for one key require correction. Different instructors
   without reliable order skip that swimmer's claim and flag
   `ambiguous_teaching_history`. Individual claims go first by descending count.
   Both members of a pair must share the previous instructor. Report the
   smaller count. A pair losing to an individual claim receives a dispute flag.
   Blocked groups remain eligible for other instructors.
3. **Compatibility.** The [CP-SAT model](CP_SAT_specification.md) favors
   swimmer coverage, then compatibility. The default assignment floor is zero.
   Legal matches strictly below 50 after bonuses get `compatibility_below_50`.
   Exactly 50 does not trigger the flag.

## Requests and scores

Use full names and separate clauses with semicolons. `avoid`, `no` and
`never` exclude the instructor for the whole booking, ignoring case.
`prefer` and `always` use exact names. The strongest applicable bonus across
both members applies once, capped at 100. An `always` request cannot force
an assignment. See the [parser](../solvers/python_cpsat/engine/notes_parser.py)
and [request tests](../solvers/python_cpsat/engine/tests/test_notes_integration.py).

Each job snapshots its selected reference files for matching and explainability.
[Alternative comparisons](../backend/tests/test_matching_trust.py) check both
members, exclusions and occupancy without changing the proposal.

## Review and exports

[Confidence](../solvers/python_cpsat/engine/phase3_explainability.py) estimates
review need after assignment. Kept matches receive 65. Continuity has its own
base. Compatibility uses score tiers, with possible adjustments for margin,
a weaker pair member, disputes and limited choice. The fixed path supplies no
top-two scores, so its margin bonus is zero. The limited-choice check uses
the first swimmer's qualifications for pairs. See
[confidence tests](../solvers/python_cpsat/engine/tests/test_explainability.py)
and the [pending margin decision](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues/12).

Review confidence below 70 and all [flags](../core/flag_vocabulary.json).
The highest severity drives the primary review action. The filled CSV keeps
unassigned class and swimmer IDs, leaves the instructor blank and includes
`match_reason` and `match_reason_code`. The
[synthetic pipeline](../backend/tests/test_synthetic_acceptance.py) compares
bookings against saved results, response and exports, including recovery.

## Unassigned reasons

For fixed rosters, each entry in `unassigned_groups` includes `class_id`, its
ordered member `ids`, and the shared `reason_code`, `reason` and
`reason_details`. The same reason fields appear on each member's `unassigned`
entry. The details use string IDs and omit request and needs text.

| Code | What the run established |
| --- | --- |
| `missing_required_information` | Required booking information or a usable pool is missing. The `missing_information` map identifies the missing fields. |
| `qualification_failure` | No usable instructor meets the whole booking's qualifications. `requirements` lists gaps by qualification and swimmer. |
| `request_exclusion` | Blocking requests rule out every qualified instructor. `blocking_swimmer_ids` identifies swimmers whose requests block qualified instructors. |
| `capacity_shortage` | At least one instructor is eligible and the entire usable pool is occupied. |
| `competing_assignment` | Some of the usable pool is idle and every eligible instructor has another booking. `competing_assignments` lists the class IDs and the existing match types (`pre-assigned`, `continuity`, or `compatibility`). |
| `below_min_auto_assign_score` | The run's configured score floor prevents each idle eligible instructor from being auto-assigned. |
| `unassigned_with_eligible_instructor` | At least one idle instructor meets the booking requirements and score floor. The result provides no proven blocker. |

Diagnosis uses the selected usable pool and completed assignments. It checks
qualifications before exclusions and occupancy. It preserves specific
missing-field reasons from validation. Recovery can still display older results
with only a reason string. A successful proposal may contain zero assignments.
