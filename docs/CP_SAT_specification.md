# Fixed-roster CP-SAT model

The [product contract](product-contract.md) defines the booked groups and
constraints. The February 2026 instructor-first prototype is superseded.
See [matching rules](matching-process-rules-and-guidelines.md) for input
validation, continuity, review and export behavior.

## Decision variables

The [worker](../solvers/python_cpsat/solver_wrapper.py) partitions incomplete
bookings, validates kept assignments and reserves eligible continuity matches.
Only remaining groups and free instructors enter
[`_build_fixed_class_model`](../solvers/python_cpsat/engine/fixed_class_workflow.py).
There is one Boolean per class and instructor combination. Individual and
pair variables share instructor capacity. A pair always occupies one seat.

Each class and instructor has an upper bound of one assignment. An equality
would make understaffed slots infeasible. Qualification failures, exclusions,
invalid pairs and scores below an explicit assignment floor force the
corresponding variables to zero.

## Objective

Maximize `W × assigned swimmers + sum of selected scaled scores`.
An individual contributes one swimmer and a pair contributes two. Each
booking contributes one score. The model uses one plus the sum of all
candidate scaled scores for W. With nonnegative scores, even the largest
possible compatibility improvement cannot outweigh one extra swimmer.

This lets the solver trade off competing assignments across the remaining
pool. Kept assignments and eligible continuity claims have already consumed
capacity. Compatibility optimality therefore applies only to this subproblem.
The [solver configuration](../solvers/python_cpsat/engine/config.py) controls
scaling and search. A time-limited feasible solution can be returned without
proof of optimality. Other than feasible or optimal, status is a failure.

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
