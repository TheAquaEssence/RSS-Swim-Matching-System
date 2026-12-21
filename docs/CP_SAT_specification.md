# Fixed-roster CP-SAT model

The [product contract](product-contract.md) defines the booked groups and
constraints. The February 2026 instructor-first prototype is superseded.
See [matching rules](matching-process-rules-and-guidelines.md) for input
validation, continuity, review and export behavior.

## Decision variables

The [worker](../solvers/python_cpsat/solver_wrapper.py) partitions incomplete
bookings and reserves validated Keep assignments.
Only remaining groups and free instructors enter
[`_build_fixed_class_model`](../solvers/python_cpsat/engine/fixed_class_workflow.py).
There is one Boolean per class and instructor combination. Individual and
pair variables share instructor capacity. A pair always occupies one seat.

Each class and instructor has an upper bound of one assignment. An equality
would make understaffed slots infeasible. Qualification failures, exclusions,
and invalid pairs force the corresponding variables to zero. An explicit
compatibility floor applies to new matches. The default floor is zero.

## Objective

Maximize the assigned swimmer count, counting a fixed pair twice. Fix that
optimum. For each claim strength and confirmed private tie-break, in descending
order, maximize the number of selected booking-instructor edges of that rank.
Fix each optimum before considering the next rank. This compares the sorted
lists lexicographically, including when one is a prefix of the other. Even
two weaker claims cannot displace a stronger one. Keep the longest current
individual relationship on each edge.

When claim groups use different measures, test whether their best outcomes
can coexist at maximum coverage. For example, a third booking may need one
of two regular instructors. Identify the conflicting groups, compare their
claims on a shared measure and repeat. If no common measure exists, flag
those relationships for review and omit their continuity priority. Independent
groups retain their own measures.

With coverage and claim ranks fixed, probe for bookings whose inclusion
can still change. Among those bookings, prefer inclusion in ascending
SHA-256 order of the UTF-8 registration term, a zero byte and the string
class ID. The slot importer supplies the class Session field. This never
uses a history label or the run date. For missing or conflicting terms,
use the empty term with the same separator and string class ID. This draw
is reproducible across restarts and input ordering. All participating bookings
require staff acknowledgement of the missing common term before finalization.
The selection is fixed before optimizing compatibility.

The [quality stages](../solvers/python_cpsat/engine/slot_quality.py) use
score hundredths. A booking contributes its score times its assessed member
count. Two known partners use the harmonic mean, one uses that swimmer's
score and zero contribute nothing. A measured zero still counts. Include
assessed Keep assignments in the total, denominator and minimum. With
no assessments, skip score comparisons.

1. Prove the maximum total M. With N assessed swimmers, require every
   subsequent total to be at least M − 200N. Never round a slot average
   to decide eligibility.
2. Maximize the minimum individual score under that bound, then fix it.
3. For each booking with former familiarity, find its best feasible
   booking score under those same constraints. Maximize the number of
   familiar bookings within 500 hundredths of their respective best.
   Missing scores have no numerical preference. A verified continuity
   edge already has its own higher priority.
4. Retain the greatest weighted total among residual ties. Canonical input
   ordering and single-worker search make the remaining choice reproducible
   with the pinned solver. Record changed choices and alternatives.

A timeout without proof of a required optimum fails the solve. For a lost
claim, test the forced edge against the maximum coverage model before
attributing the loss to coverage.

## Why these scores

Rankings let staff order options without calibrating absolute scores. Linear
points reward higher ranks. Primary traits carry twice the weight of secondary
traits. Normalizing color and style independently gives each equal influence
despite the different numbers of options. Distinct traits constrain the best
and worst attainable totals. A Do-It-All primary style gets a fixed versatility
bonus while its secondary style differentiates instructors.

The [scorer](../core/scoring/compatibility_scorer.py) combines the two swimmers'
scores with a harmonic mean. For example, 90 and 30 yield 45. A weak fit
pulls the pair down, and a zero gives zero before any request bonus.
Use the [weights and bounds](../core/scoring/config.py) and
[scoring tests](../core/scoring/tests/test_compatibility_scorer.py) for exact
calculations. Confidence is calculated after matching and cannot change the
objective.

## Verification

Run `python scripts/task.py solver --test` for hard constraints, age boundaries
and synthetic end-to-end results. Use `python scripts/task.py scores --test`
for scoring and alternative comparisons. The worker validates the combined
assignments before reporting success.

## Comparing runs

Current settings, from [config.py](../solvers/python_cpsat/engine/config.py)
and `_resolve_time_limit_seconds` in
[phase2_cpsat.py](../solvers/python_cpsat/engine/phase2_cpsat.py):

- Fixed slots use one worker, canonical variable order and the default seed.
  The legacy solver keeps its own worker configuration.
- **Time limit:** by the number of groups and instructors left to optimize:
  20 s up to 75 of each, 30 s up to 250, 45 s up to 450, otherwise 60 s. A
  positive `config.max_time_seconds` in `request.json` overrides it; the app
  sets none. The backend stops the
  solver process after 300 s.

To compare solver changes, generate one job from synthetic inputs
([headless recipe](../examples/demo/README.md#run-headless)), then replay its
saved request before and after the change:

```sh
python -m solvers.python_cpsat.solver_wrapper DATA_DIR/jobs/JOB_ID/request.json SCRATCH/before/result.json
```

Use `after/` for the second run. Compare `matches`, `unassigned` and `summary`
in `result.json`, or `classes_filled.csv`; paths and report timestamps differ
anyway. The request points at the job's saved inputs, so keep that job folder.
Replay skips the backend steps (assignment choice, history and pool
preparation). For changes there, generate both jobs through the app with the
same selections.

Compare the selected booking IDs, continuity claims, assessed counts,
maximum and final averages, minimum individual score and decision reasons.
Use the same references, term, history, pool and solver version. Row order
and removal of an assessment must leave equally entitled shortage selections
unchanged. Instructor choices may change with assessment data.
