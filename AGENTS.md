# Aqua Essence

Local-first Windows desktop app (Electron, FastAPI, OR-Tools CP-SAT) that assigns
instructors to fixed swimmer bookings.

## Read first

From the root, run `python scripts/task.py` for topics, then
`python scripts/task.py TOPIC` for source locations and tests. Add `--test` to run.
[Task map](docs/agents/README.md) covers desktop and other work.
[Domain](docs/agents/domain.md), [decisions](docs/decisions.md) and
[matching rules](docs/matching-process-rules-and-guidelines.md) before design.
[Privacy](docs/privacy-and-data-retention.md) before touching data.
[GitHub](docs/agents/issue-tracker.md) before issue operations and
[labels](docs/agents/triage-labels.md) before triage.

## Matching invariants

One 30-minute slot. Assign only supplied instructors to booked individuals and
fixed pairs. Never regroup, move bookings or schedule shifts. Offer Keep/Reassign
for existing assignments. [HC-1–4](docs/product-contract.md#safety-and-input-validation)
apply across Keep, continuity and new matches. One group per instructor and vice
versa. Check both members for adapted, baby (under 2.5) and adult (18+) needs.
Reject pairs over one RSS level or two years apart. Notes and scores cannot
override these limits. Validate the combined result. Preserve string
IDs with leading zeroes and show unassigned bookings through export.

## Setup

Python 3.14 and Node 24. Windows:
[development guide](docs/development.md#windows-contributor-setup). Linux, with
another venv folder if `.venv` is a Windows one:

```sh
python3.14 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
npm --prefix desktop ci --ignore-scripts
```

## Verify

See [checks](docs/agents/checks.md). Report skips and gaps.

```sh
python -m pytest -q -rs
python -m ruff check .
python -m mypy
npm --prefix desktop run check
npm --prefix desktop test
python scripts/check_commit_attribution.py
```

Desktop tests expect Windows paths: 5 of 29 fail on Linux
(`backend-process.test.cjs`, `download_bridge.test.cjs`).
For matching changes, [run the demo headless](examples/demo/README.md#run-headless)
through the app API. `python -m solvers.python_cpsat.engine` is the legacy CLI.

Select `classes.csv` first: selecting a class file clears the history selection.
Then select swimmers, instructors and history, and generate.

See [environment variables and entry points](docs/development.md#environment-variables)
and [comparing runs](docs/CP_SAT_specification.md#comparing-runs).

## Where things live

See [architecture](docs/architecture.md).

- Scoring weights: `core/scoring/config.py`
- CP-SAT settings and thresholds: `solvers/python_cpsat/engine/config.py`
- Flags: `core/flag_vocabulary.json`
- Database migrations: `backend/db.py`

## Limits

Do not change without an explicit decision: hard constraints, loopback/token
security, worker isolation, persistence guarantees, released migrations or
tracked demo fixtures. Do not revive retired solvers.

Stop and ask about unresolved product decisions, matching policy changes,
dependency upgrades, releases and publishing.

## Data and workflow

Use only synthetic fixtures and public reference tables. Never read or copy
operational data, notes, exports or logs for development or publication.
Preserve user edits and the private archive. Before pushing or publishing,
scan tracked content and public metadata for internal tool or agent branding
and remove it. Use project branch prefixes such as `fix/` or `feature/`.
[CONTRIBUTING](CONTRIBUTING.md) sets issue sections and commit attribution;
CI rejects unapproved `Co-Authored-By` trailers.
