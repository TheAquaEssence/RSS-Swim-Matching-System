# Development checks

Use the [Windows setup](../development.md#windows-contributor-setup) and
activated environment from the root. For browser checks with [synthetic
inputs](../../examples/demo/), run in PowerShell

```powershell
$scratch = Join-Path ([IO.Path]::GetTempPath()) ("aqua-" + [guid]::NewGuid())
python start.py --no-browser --data-dir $scratch
```

## Setup

Python 3.14 and Node 24. Windows:
[development guide](../development.md#windows-contributor-setup). Linux, with
another venv folder if `.venv` is a Windows one:

```sh
python3.14 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
npm --prefix desktop ci --ignore-scripts
```

On either system, turn on the Git hooks once per clone:

```sh
git config core.hooksPath .githooks
```

Each commit then runs Ruff and mypy, and each push also checks commit attribution.
They take seconds and check the whole working tree. They do not run the Python or
desktop tests. If the environment is not in `.venv`, name its interpreter with
`git config aqua.python /path/to/python`.

## Verify the change

- Run `python scripts/task.py TOPIC --test` with a [mapped topic](README.md).
  This uses disposable application data. Add regression tests for behavior changes.
- Run [full checks](../development.md#verification). Report versions, skips and gaps.
  For docs, verify links and commands. The navigation tests check the local root
  guide when present and require fewer than 4,000 bytes.
- Exercise affected renderer workflows with synthetic inputs. Desktop unit tests
  exclude standalone `*.smoke.cjs` scripts. For packaging, follow the
  [Windows smoke guide](../../packaging/electron/README.md) on a fresh build.
  Report installer and upgrade results separately.

## Verify a fixed-roster handoff

From a fresh clone, record `git rev-parse HEAD` and check that
`git status --porcelain` is empty before setup. Run
`python scripts/task.py handoff --test` for factory checks and the five regression
suites. Record test counts and run the full checks above.
