# Task map

Choose the row closest to the behavior you need to change. Start with its test
and follow the source links across components only as needed. See
[development checks](checks.md) for setup, test commands and release verification.

## Which document governs the task?

- **Requirements and design** — Follow the [domain guide](domain.md). Use the
  [product contract](../product-contract.md) for scope and pending decisions
  and [decisions](../decisions.md) for the rationale behind changes.
- **Issue work** — Read the [GitHub workflow](issue-tracker.md) before issue
  operations and the [label definitions](triage-labels.md) before triage.
- **Documentation** — Check the [overview](../../README.md), [user manual](../../USER_MANUAL.md),
  contract, decisions and [matching rules](../matching-process-rules-and-guidelines.md)
  for affected claims. Distinguish shipped behavior from approved changes and
  proposals. Dated audits and the private archive are historical evidence.
  Verify old gap reports against the current implementation and tests.

## Where does the behavior live?

| Task | Start in | Focused tests |
| --- | --- | --- |
| Import bookings and preserve group identity | [Jackrabbit bundle contract](../jackrabbit-exporter.md), [roster conversion](../../backend/jackrabbit_roster.py) | [Import through export](../../backend/tests/test_jackrabbit_roster.py) |
| Keep or reassign instructors | [Staff prompt](../../frontend/assignment_choice.js), [generation service](../../backend/services/generation_service.py), [choice validation](../../backend/services/assignment_choice.py) | [Run lifecycle](../../backend/tests/test_run_lifecycle.py) |
| Handle missing profiles or unstaffed groups | [Partial roster](../../solvers/python_cpsat/engine/partial_roster.py) | [Partial runs](../../backend/tests/test_partial_run.py) |
| Enforce qualifications or change optimization | [Fixed-class workflow](../../solvers/python_cpsat/engine/fixed_class_workflow.py), [hard constraints](../../solvers/python_cpsat/engine/hard_constraints.py), [solver config](../../solvers/python_cpsat/engine/config.py) | [Solver tests](../../solvers/python_cpsat/engine/tests/) |
| Resolve history or continuity | [History reduction](../../backend/history_reduction.py), [solver dispatch](../../solvers/python_cpsat/solver_wrapper.py), [fixed groups](../../solvers/python_cpsat/engine/fixed_class_workflow.py) in `continuity_pass_fixed_rosters` | [History conflicts and claim priority](../../backend/tests/test_matching_trust.py) |
| Compare scores or explain alternatives | [Shared scoring](../../core/scoring/), [reference snapshot](../../core/reference_snapshot.py), [XAI routes](../../backend/xai_router.py), [dashboard](../../frontend/xai_dashboard/) | [Reference and eligibility checks](../../backend/tests/test_matching_trust.py), [dashboard tests](../../frontend/xai_dashboard/tests/) |
| Change an API or profile editor | [FastAPI factory](../../backend/server.py), [routers](../../backend/routers/), [services](../../backend/services/), [profiles](../../core/profiles/) | [API tests](../../backend/tests/), [swimmer editor](../../backend/tests/test_swimmer_editor.py) |
| Recover a result or change storage | [Persistence rules](../persistence-safety.md), [storage](../../backend/services/storage.py), [result recovery](../../backend/services/result_recovery.py) | [Storage tests](../../backend/tests/test_storage_service.py), [restart tests](../../backend/tests/test_run_lifecycle.py) |
| Change desktop startup, renderer or packaging | [Electron lifecycle](../desktop-process-lifecycle.md), [preload](../../desktop/preload.cjs), [renderer](../../frontend/), [Windows build](../../packaging/electron/README.md) | [Desktop tests](../../desktop/tests/), [packaged smoke tests](../../packaging/smoke/) |

## Boundaries to preserve

- **Runtime** — Follow the [architecture](../architecture.md). Keep the vanilla
  HTML/CSS/JavaScript renderer sandboxed. FastAPI serves both the app and XAI.
  Python OR-Tools CP-SAT is the sole production solver. Keep its
  [worker](../../backend/solver_worker.py) isolated for crash and timeout containment.
  Do not restore retired C++ or Flask backends, plugin solvers, manifest
  discovery or `.bat` wrappers from historical documentation.
- **Imports and exports** — Jackrabbit owns its separately versioned export
  bundle. Read production loader CSVs through `DataLoader._read_csv()`.
  Preserve file and path contracts and artifact allowlists.
- **Storage** — Installed resources are read-only. Keep SQLite, editable copies,
  settings, jobs and logs under the configured application-data directory.
  Use `Path.is_relative_to()` for containment. Write settings to a temporary
  file and replace atomically. Generate job IDs with `f"job_{secrets.token_hex(16)}"`.
- **Requests and lifecycle** — Preserve loopback and token checks, defensive
  headers, JSON request validation, generation guards, worker timeouts,
  shutdown cleanup and [retention](../privacy-and-data-retention.md).
- **Domain code** — Use dataclasses for domain objects. Keep configuration
  values in their owning modules and shared flags in the
  [flag vocabulary](../../core/flag_vocabulary.json).
