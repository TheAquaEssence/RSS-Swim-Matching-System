# Matching rules for one slot

> **23 December 2026 · Owner decision pending manager review.** The
> [current matching specification](matching-spec.md#decision-29--suspend-swimmer-levels-pending-manager-review)
> supersedes earlier RSS requirements. Skip skill capture and level
> checks. Keep fixed private and semi-private swim lessons together, review
> age gaps over two years and check both swimmers’ teaching requirements.
> [Identify RSS](matching-spec.md#identifying-rss-bookings) from CAT 1 or,
> when blank, the class title. Review conflicting or missing evidence per booking.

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
- **Keep booked pairs together.** Ignore swimmer levels, including missing
  levels and differences within a pair. An age gap over two years raises a
  warning and does not hold the pair. Check teaching requirements for both
  swimmers. See [roster validation](../backend/tests/test_roster_validation.py).
- **Review program evidence per booking.** If CAT 1 conflicts with an RSS
  title, or both fields lack program evidence, verify that booking before
  matching it. Other eligible bookings can proceed. A confirmation applies
  only to that booking in this import. See
  [booking scope](../backend/tests/test_booking_scope.py).
- An unknown survey type uses the configured Non-Response ranking and raises
  `non_response_swimmer_type`. See [type normalization](../core/swimmer_types.py).
  **Unknown needs restrict staffing.** Without a usable age, the booking needs
  both baby and adult qualifications. Without a confirmed adapted answer, it
  needs an adapted-qualified instructor. Neither classifies the swimmer.
  Use **Edit swimmers** and rerun to apply corrections.
- Only the supplied pool is available. Saved and supplied profiles merge field
  by field. An unknown qualification rules an instructor out only for bookings
  that need it. Missing colors or styles leave a match unscored. See [profile decisions](decisions.md#slot-availability-and-saved-profiles)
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
from age 18. Check both members. History and scores cannot waive these
rules. The [fixed workflow](../solvers/python_cpsat/engine/fixed_class_workflow.py)
checks the combined proposal before success.

1. **Keep or Reassign.** Show existing assignments first. Keep reserves valid
   assignments. Unsafe choices require correction or Reassign. Cancellation
   leaves the source untouched. See [review tests](../backend/tests/test_run_lifecycle.py).
2. **Protected instructors.** Use only [selected history](teaching-history.md).
   Keep a returning swimmer with their most recent regular-term instructor
   for 12 months, even when another booking stays open. Either
   partner may establish a claim. Compare the longest current relationship
   per booking and instructor. At equal duration, only an explicitly private
   booking has priority. Compare claims from strongest to weakest across
   the entire slot. Never add partners’ counts.
3. **Coverage.** Maximize assigned swimmers. Each intact pair counts twice.
   An open booking names the smallest possible swap for staff to preview.
4. **Backups.** At full coverage, prefer the past instructor with the most
   lessons. Giving one up for coverage raises a review flag.
5. **Shortages.** Resolve equally entitled places by registration term and
   stable class IDs. If a common term is unavailable, flag the provisional
   ID-only order. See the [slot model](CP_SAT_specification.md).
6. **Compatibility.** Weight each booking by assessed members. Use the
   harmonic mean for two, the assessed member's score for one and no score
   for neither. Unknown members still count for coverage and eligibility.
   Within two points of the best slot average, maximize the weakest assessed
   individual score. Then prefer familiar instructors within five points
   of the best feasible score for that booking. The limits never stack.
   The default assignment floor is zero.
   Legal matches strictly below 50 get `compatibility_below_50`.
   Exactly 50 does not trigger the flag.

## Notes and scores

General notes never affect Keep, eligibility, scores, flags or alternatives.
Earlier versions read requests from them. Staff read the notes beside each
booking and can block an instructor for a swimmer. A block is mandatory, like a
qualification, and applies to the whole booking of a pair.

Each job snapshots its selected reference files for matching and explainability.
[Alternative comparisons](../backend/tests/test_matching_trust.py) check both
members and occupancy without changing the proposal.

## Review and exports

[Confidence](../solvers/python_cpsat/engine/phase3_explainability.py) estimates
review need after assignment. Kept matches receive 65. Continuity has its own
base. Compatibility uses score tiers and can deduct for a weaker pair member,
a continuity dispute, or a single qualified instructor in the supplied pool.
A dispute marks a protected claim that lost to a stronger one. Partial continuity uses compatibility confidence. The
limited-choice check uses both swimmers' qualifications. See
[confidence tests](../solvers/python_cpsat/engine/tests/test_explainability.py).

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
entry. The details use string IDs and omit needs text.

| Code | What the run established |
| --- | --- |
| `missing_required_information` | Required booking information or a usable pool is missing. The `missing_information` map identifies the missing fields. |
| `qualification_failure` | No usable instructor meets the whole booking's qualifications. `requirements` lists gaps by qualification and swimmer. `unverified_instructors` lists people whose unknown permission, once confirmed, could staff the booking. |
| `capacity_shortage` | At least one instructor is eligible and the entire usable pool is occupied. |
| `competing_assignment` | Some of the usable pool is idle and every eligible instructor has another booking. `competing_assignments` lists the class IDs and the existing match types (`pre-assigned`, `continuity`, or `compatibility`). |
| `below_min_auto_assign_score` | The run's configured score floor prevents each idle eligible instructor from being auto-assigned. |
| `unassigned_with_eligible_instructor` | At least one idle instructor meets the booking requirements and score floor. The result provides no proven blocker. |

Diagnosis uses the selected usable pool and completed assignments. It checks
qualifications before occupancy. It preserves specific
missing-field reasons from validation. Recovery can still display older results
with only a reason string. A successful proposal may contain zero assignments.
