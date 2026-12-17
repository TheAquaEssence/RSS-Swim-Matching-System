# Contributing

Start with the [task map](docs/agents/README.md) or run `python scripts/task.py`
for focused source locations and tests. See [development](docs/development.md)
for setup and full verification.

## Commit attribution

Every commit in the public repository must include exactly these privacy-safe
trailers:

```text
Co-Authored-By: Daniel Nwogo <118936910+nigerianpickle@users.noreply.github.com>
Co-Authored-By: Ibrahim Mamman <97623924+Nabxz@users.noreply.github.com>
```

CI validates the complete public history and rejects missing, duplicated, or
additional `Co-Authored-By` trailers.

## Changes

- Keep commits focused and preserve unrelated working-tree changes.
- Keep pull requests small: one issue or concern each. Split cleanup batches by
  area so each can be reviewed and reverted on its own.
- Add tests for behavior changes and update the relevant current document.
- Use synthetic fixtures and invented identifiers only.
- Do not weaken matching hard constraints, local-host security, process
  isolation, or persistence guarantees without an explicit reviewed decision.
- Coordinate CSV contract changes with external integrations.

Before publishing a change, run Ruff, the complete Python suite, and any
affected desktop or packaging checks listed in the developer guide.

## Pull requests

Explain the problem, the chosen boundary, user impact, and verification. Keep
file moves separate from behavior changes when practical. Do not attach real
swimmer, instructor, enrollment, medical, job, report, or log data.

## Task tracking

Use [GitHub issues](https://github.com/TheAquaEssence/RSS-Swim-Matching-System/issues)
for accepted work, starting from the
[issue template](.github/ISSUE_TEMPLATE/task.md). Search existing issues before
creating one. Describe the
observed problem and supporting source or synthetic reproduction. Include explicit
Scope, Acceptance criteria, Dependencies, and Verification limits sections in
each issue. State when there are no dependencies, distinguish required decisions
from implementation prerequisites, and identify what existing checks do not prove.
Link fixes to their issue and record verification
before closing it. Keep unresolved product decisions distinct from approved
implementation work; the product contract remains authoritative.

Keep implementation plans and task breakdowns in individual GitHub issues; do not
add plan documents to the repository or duplicate issue status in local task lists.
Assign exactly one priority label: `priority:critical` for matching safety or core
correctness blockers, `priority:high` for important pilot or release work,
`priority:normal` for supporting improvements, and `priority:low` for deferred
maintenance or decisions. Priority does not override dependencies; complete an
issue's prerequisites before closing it.
Dated reviews remain evidence
snapshots. Exporter work belongs in the separate Jackrabbit Exporter repository.

## Security

Do not open a public issue for a suspected vulnerability or include
operational data in a report. Follow [SECURITY.md](SECURITY.md).
