# Fixed-slot optimization

The app solves each fixed slot with [minimum-cost flow](#minimum-cost-flow).
The CP-SAT model described first defines the same objective. It stays in the
source as the comparison baseline and rollback.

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
would make understaffed slots infeasible. Qualification failures
and invalid pairs force the corresponding variables to zero. An explicit
compatibility floor applies to new matches. The default floor is zero.

## Objective

Start with protected instructors. For each claim strength and confirmed private
tie-break, in descending order, maximize the number of selected booking-instructor edges of that rank.
Fix each optimum before considering the next rank. This compares the sorted
lists lexicographically, including when one is a prefix of the other. Even
two weaker claims cannot displace a stronger one. Keep the longest current
individual relationship on each edge.

Claims sharing a booking or instructor need a common measure. If none exists,
flag those relationships for review and omit their priority. Other claims
cannot conflict before coverage, so each group keeps its own measure.

Next maximize the assigned swimmer count, counting a fixed pair twice, and fix
that optimum. Then compare backups the same way, by each instructor's best known
total of regular-term lessons, the private tie-break and, within one booking,
the more recent instructor.

With coverage and all ranks fixed, probe for bookings whose inclusion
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
   Missing scores have no numerical preference. Protected and backup
   edges already have their own higher priority.
4. Retain the greatest weighted total among residual ties. Canonical input
   ordering and single-worker search make the remaining choice reproducible
   with the pinned solver. Record changed choices and alternatives.

A timeout without proof of a required optimum fails the solve. A lost
protected claim always lost to another one. For a lost backup, test the forced
edge with the protected claims fixed, then again at full coverage, before
attributing the loss to coverage.

[`slot_swaps.py`](../solvers/python_cpsat/engine/slot_swaps.py) then looks at each
open booking that a protected instructor could teach. One flow per instructor
finds the fewest moves that cover it while everyone assigned stays assigned and
every other protected instructor stays put. It never changes the result.

## Minimum-cost flow

Each booking sends one unit to an eligible instructor or, while allowed, to an
unassigned arc. Each instructor passes on at most one unit, so groups stay
fixed and nobody teaches twice. A pair is one unit with a coverage weight of
two. [`slot_flow.py`](../solvers/python_cpsat/engine/slot_flow.py) holds the
network and [`flow_priorities.py`](../solvers/python_cpsat/engine/flow_priorities.py)
the priority order.

| Priority | How flow enforces it |
| --- | --- |
| Eligibility and Keep | Ineligible arcs never exist. Kept bookings and instructors are removed first. |
| Each protected rank, coverage, then each backup rank | One flow per step. Its node prices identify every assignment with the same optimum, and later stages can use only those. |
| Shortage draw | Residual paths find bookings that can still vary. Flows then follow the draw order. |
| Maximum average | One flow over weighted score hundredths. |
| Two-point limit and weakest score | Search the score floors. Each floor removes weaker arcs and one flow gives the best remaining total. |
| Five-point familiarity | Residual shortest paths give every instructor's best slot total, and so each booking's best feasible score. |
| Most familiar bookings, then highest total | See below. |

Each claim rank is settled separately. The shortage draw uses powers of two
for at most 16 bookings at a time and fixes each batch before the next.
Settling the prices also proves each narrowed result independently of the
OR-Tools status.

**Where one flow is not enough.** Maximizing familiar bookings while the slot
total stays above the fairness limit adds a constraint across the whole slot.
A single flow can miss the exact answer. The solver uses combined flow
objectives as an upper limit, tries exchanges between the two nearest flows
and branches on one familiar assignment if a gap remains. It returns only a
proven optimum. Branching is rare, but its worst case is exponential. The time
limit still applies between flows, and reaching it fails the slot rather than
returning an unproven result.

**Exact ties.** Both optimizers agree on staffed bookings, claims, averages
and the weakest score. When several assignments are equal under every rule,
each picks one reproducibly, but not necessarily the same one. The recorded
alternative and the minimum before fairness can then differ too. Even when
the final assignment agrees, a tie at the maximum-average stage can change
which bookings show a fairness explanation. A tie before the familiarity
preference can likewise change which reassignments are explained.

**Rollback.** Set `fixed_optimizer` to `cp_sat` in
[config.py](../solvers/python_cpsat/engine/config.py) and rebuild. For a single
replay, set `config.fixed_optimizer` in `request.json`. The app never sets it.
[Cutover tests](../backend/tests/test_slot_optimizer_cutover.py) run both
through the isolated worker and check the downloads.

## Why these scores

Rankings let staff order options without calibrating absolute scores. Linear
points reward higher ranks. Primary traits carry twice the weight of secondary
traits. Normalizing color and style independently gives each equal influence
despite the different numbers of options. Distinct traits constrain the best
and worst attainable totals. A Do-It-All primary style gets a fixed versatility
bonus while its secondary style differentiates instructors.

The [scorer](../core/scoring/compatibility_scorer.py) combines the two swimmers'
scores with a harmonic mean. For example, 90 and 30 yield 45. A weak fit
pulls the pair down, and a zero gives zero. General notes do not affect the score.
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

- Fixed slots sort bookings and instructors by ID. The CP-SAT baseline uses one
  worker, canonical variable order and the default seed.
  The legacy solver keeps its own worker configuration.
- **Time limit:** by the number of groups and instructors left to optimize:
  20 s up to 75 of each, 30 s up to 250, 45 s up to 450, otherwise 60 s. A
  positive `config.max_time_seconds` in `request.json` overrides it; the app
  sets none. The backend stops the
  solver process after 300 s.

To compare solver changes, generate one job from synthetic inputs
([headless recipe](../examples/demo/README.md#run-headless)), then replay its
saved request before and after the change. The worker reads history evidence
beside the result, so copy the whole job folder first:

```sh
cp -r DATA_DIR/jobs/JOB_ID SCRATCH/before
python -m solvers.python_cpsat.solver_wrapper SCRATCH/before/request.json SCRATCH/before/result.json
```

Use `after/` for the second run. To compare the two optimizers on seeded
synthetic slots, with timings and memory, run
`python scripts/compare_slot_optimizers.py`. Compare `matches`, `unassigned` and `summary`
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

### Replaying past slots

[replay_slots](../data_generation/replay_slots.py) matches the slots in a
format version 4 export again and compares each booking with the staff choice.

```powershell
python -m data_generation.replay_slots --bundle "$private/export.json" `
  --profiles "$private/instructors.csv" --output "$private/replay-01"
```

The output folder must be new and outside the repository. `comparison.csv`
holds one row per booking with both instructors, their history and one reason.
`problems.txt` lists any result that breaks a matching rule. The terminal
shows counts only. Exit status 1 means a broken rule or an unexplained
difference.

Before matching, the replay removes every staff assignment and every past
class that began on or after the swimmer's booking. A class still running
then ends the day before. It cannot restore everything known at the time:

- The pool is the staff who taught the slot's supported bookings. Jackrabbit
  does not show who else was free.
- Qualifications, teaching profiles and swimmer details are today's.
- Saved assessments and blocks are not used. Notes are only marked as present.

### Comparing with independent assignments

For an authorized local comparison, keep reference assignments out of the
input files, saved profiles, assessments and history. Generate with Reassign.
Use [compare_reassign](../data_generation/compare_reassign.py) on each
completed solver job directory with a separate in-memory mapping from class
ID to the member IDs and one reference instructor ID. Preserve string IDs.
First exclude ambiguous references or changes in program, registration
period, weekdays, times and purchased size. The helper checks membership,
rejects retained assignments and reads the job's own reference tables.
It does not write files or rerun matching.

Count excluded, unassigned, same and different separately. The agreement
denominator is same plus different. Other counts describe differences
and may overlap. An occupied instructor requires a slot-wide change.
A qualification gap includes unconfirmed permission. The comparison uses
both partners and distinguishes missing assessments, incomplete teaching
profiles and absent counted history. A score tie uses solver precision for
one booking. It cannot establish an equally good complete assignment.
An equivalent swap or replacement passes qualifications for every affected
member, has identical individual and booking scores (including missing
scores) and involves no counted familiarity for the affected bookings.
This is a sufficient test only. Other ties can require longer chains.
With no scored edges the flow optimizer uses canonical order after
coverage, continuity and shortage decisions. Enrollment alone gives no
familiarity or continuity. These diagnostics
cannot establish staff preferences or why a human made a choice.
