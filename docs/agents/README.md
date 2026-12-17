# Task map

Run `python scripts/task.py` at the repository root to list topics.
`python scripts/task.py history` locates the reducer, fixed-roster call, implementation
and priority tests. Add `--test` to run them. The legacy `continuity_pass` handles
the fallback branch. Use `keep` for pair qualifications, `rankings` for save
validation and `pipeline` for synthetic generation through export.

- **Desktop** — [Lifecycle](../desktop-process-lifecycle.md), [preload](../../desktop/preload.cjs),
  [shell tests](../../desktop/tests/) and [packaging](../../packaging/electron/README.md).
- **Cross-component changes** — [Architecture](../architecture.md) and
  [engineering rules](../development.md#engineering-rules).
- **Requirements** — [Terms](../../GLOSSARY.md), [domain guide](domain.md) and
  [matching rules](../matching-process-rules-and-guidelines.md).
- **Verification** — [Checks](checks.md). For navigation changes run
  `python -m pytest -q scripts/tests/test_task.py`.
- **Issues** — [Tracker](issue-tracker.md) and [triage](triage-labels.md).
