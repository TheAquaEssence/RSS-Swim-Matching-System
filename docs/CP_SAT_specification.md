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

## Comparing runs

Current settings, from [config.py](../solvers/python_cpsat/engine/config.py)
and `_resolve_time_limit_seconds` in
[phase2_cpsat.py](../solvers/python_cpsat/engine/phase2_cpsat.py):

- **Workers:** `num_workers` is `0`, meaning all cores.
- **Seed:** not set, so the OR-Tools default `random_seed` of 1 applies. It does
  not make parallel search repeatable.
- **Time limit:** by the number of groups and instructors left to optimize:
  20 s up to 75 of each, 30 s up to 250, 45 s up to 450, otherwise 60 s. A
  positive `config.max_time_seconds` in `request.json` overrides it; the app
  sets none. `CPSAT['max_time_seconds']` is not read. The backend stops the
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

Results may differ without a code change when:

- Several assignments tie on the objective. Any of them can be returned, and
  which one can change between runs or machines. Equal `assigned_swimmers` and
  an equal total `compatibility_score` mean equally good results.
- CP-SAT hits the time limit. It returns the best found so far, which depends on
  machine speed and load. The result does not record this; check
  `optimization_ms` in the `solver.python_cpsat` [log](development.md#environment-variables).
  Well below the limit means the solve finished and the result is optimal.
- Inputs differ: class row order, history selection, saved instructor profiles,
  reference tables or the OR-Tools version.
