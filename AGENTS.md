# Aqua Essence

Local-first Windows desktop app (Electron, FastAPI, OR-Tools min-cost flow) that assigns
instructors to fixed swimmer bookings.

## Read first

Run `python scripts/task.py` at root, then `python scripts/task.py TOPIC`
for sources and tests. Add `--test` to run.
[Task map](docs/agents/README.md) covers desktop and other work.
[Domain](docs/agents/domain.md), [decisions](docs/decisions.md) and
[matching rules](docs/matching-process-rules-and-guidelines.md) before design.
[Privacy](docs/privacy-and-data-retention.md) before touching data.
[GitHub](docs/agents/issue-tracker.md) before issue operations and
[labels](docs/agents/triage-labels.md) before triage.

## Matching invariants

Match each 30-minute slot independently. Use supplied staff and fixed bookings.
Never regroup, move bookings or schedule shifts. Offer Keep/Reassign
for existing assignments. [HC-1–4](docs/product-contract.md#safety-and-input-validation)
apply across Keep, continuity and new matches. One group per instructor and vice
versa. Check both members for adapted, baby (under 2.5) and adult (18+) needs.
Ignore swimmer levels, including differences within a fixed pair. Warn, without holding, when they are over
two years apart. Ignore general notes. Scores cannot override these limits. Validate the combined result. Preserve string
IDs with leading zeroes and show unassigned bookings through export.

## Verify

See [setup and checks](docs/agents/checks.md). Report skips and gaps.

```sh
python -m pytest -q -rs
python -m ruff check .
python -m mypy
npm --prefix desktop run check
npm --prefix desktop test
python scripts/check_commit_attribution.py
```

For UI changes, run the [renderer checks](renderer/README.md#build-and-verify)
with isolated synthetic profiles.
For matching changes, [run the demo headless](examples/demo/README.md#run-headless)
through the app API. `python -m solvers.python_cpsat.engine` is the legacy CLI.

Select `classes.csv` first (clears history), then swimmers, instructors and
history. Generate.

See [environment variables and entry points](docs/development.md#environment-variables)
and [comparing runs](docs/CP_SAT_specification.md#comparing-runs).

## [Architecture](docs/architecture.md)

- Scoring weights: `core/scoring/config.py`
- Solver: `solvers/python_cpsat/engine/config.py`
- Flags: `core/flag_vocabulary.json`
- Migrations: `backend/db.py`

## Limits

Do not change without an explicit decision: hard constraints, loopback/token
security, worker isolation, persistence guarantees, released migrations or
tracked demo fixtures. Do not revive retired solvers.

Stop and ask about unresolved product decisions, matching policy changes,
dependency upgrades, releases and publishing.

## Data and workflow

Use synthetic fixtures and public reference tables for development and automated
tests. For a live pilot explicitly authorized by the user, process the minimum
real Jackrabbit data needed for the agreed scope on the authorized workstation.
The user signs in. Never request, inspect or store credentials or session tokens.
Keep Jackrabbit read-only. Local capture, export, import, matching and comparison
are allowed in a dedicated private profile outside the checkout. Never overwrite
the working database or publish trial assignments.

Follow [privacy and retention](docs/privacy-and-data-retention.md). Keep raw
records, IDs, notes, screenshots, exports and logs out of chat, repositories,
fixtures and external services. Inspect records locally and return only aggregate
counts and structural findings. Verify scope before expanding a live pilot.

Preserve user edits and the private archive. Before pushing or publishing,
scan tracked content and public metadata for internal tool or agent branding
and remove it. Use project branch prefixes such as `fix/` or `feature/`.
[CONTRIBUTING](CONTRIBUTING.md) sets issue sections and commit attribution;
CI rejects unapproved `Co-Authored-By` trailers.
