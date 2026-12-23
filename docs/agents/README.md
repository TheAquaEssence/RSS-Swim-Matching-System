# Task map

Run `python scripts/task.py` at the repository root to list topics.
`python scripts/task.py history` locates the reducer, fixed-roster call, implementation
and priority tests. Add `--test` to run them. Use `keep` for pair qualifications,
`rankings` for save validation and `pipeline` for synthetic generation through
export.

The app's history path runs in this order:

1. Input reduction: [`_prepare_historical_pairings`](../../backend/services/generation_service.py)
   calls [`read_history`](../../backend/services/source_readiness.py), which calls
   [`reduce_database_history`](../../backend/history_reduction.py).
   [Input capture](../../backend/services/input_snapshot.py) uses the selected
   CSV or reads all saved terms by default, optionally narrowed to selected sessions.
   No-history runs read neither source.
2. Dispatch: [`solver_wrapper.py`](../../solvers/python_cpsat/solver_wrapper.py)
   takes the `use_fixed_class_rosters` branch.
3. Matching: `continuity_pass_fixed_rosters` collects claims. The fixed
   [fixed-slot workflow](../../solvers/python_cpsat/engine/fixed_class_workflow.py)
   fixes coverage and claim priorities before scoring. See the
   [history contract](../teaching-history.md) and [priority tests](../../solvers/python_cpsat/engine/tests/test_slot_continuity.py).
4. Priority test: `test_reduced_history_keeps_longer_relationship_first_in_continuity`
   in [`test_matching_trust.py`](../../backend/tests/test_matching_trust.py).

The legacy `continuity_pass` in
[`phase1_continuity.py`](../../solvers/python_cpsat/engine/phase1_continuity.py)
serves only the fallback branch. The app requires a fixed roster, so it does not
take that branch.

- **Desktop** — [Lifecycle](../desktop-process-lifecycle.md), [preload](../../desktop/preload.cjs),
  [shell tests](../../desktop/tests/) and [packaging](../../packaging/electron/README.md).
- **Cross-component changes** — [Architecture](../architecture.md) and
  [engineering rules](../development.md#engineering-rules).
- **Requirements** — [Terms](../../GLOSSARY.md), [domain guide](domain.md) and
  [matching rules](../matching-process-rules-and-guidelines.md).
- **Verification** — [Checks](checks.md). For navigation changes run
  `python -m pytest -q scripts/tests/test_task.py`.
- **Issues** — [Tracker](issue-tracker.md) and [triage](triage-labels.md).
