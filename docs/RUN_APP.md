# Run Aqua Essence

## Windows desktop

Run the supplied **Aqua-Essence-Setup-0.2.0-x64.exe** installer, then open
**Aqua Essence** from the desktop or Start menu. The installer includes Electron,
the matching service, Python, the solver and local resources. No separate
browser, terminal, Python or Node.js installation is required.

Use the shortcut to **Aqua Essence.exe**. An older **AquaEssence** shortcut
pointing into `backend/build/Release` launches the legacy program. Closing
the desktop window shuts down its local service. Press Alt for the menu bar.

See the [user manual](../USER_MANUAL.md) for staff workflows and the
[Windows build guide](../packaging/electron/README.md) for packaging.

## Source development

Follow the [Windows contributor setup](development.md#windows-contributor-setup).
With the virtual environment active, run `python start.py` from the root.
This starts Electron via `npm --prefix desktop start` using the active Python.
Use `--data-dir` for a separate desktop profile.

### Browser-only development

To open the interface in a browser for development, use the source checkout
and a fresh directory in PowerShell.

```powershell
$scratch = Join-Path ([IO.Path]::GetTempPath()) ("aqua-" + [guid]::NewGuid())
python start.py --dev-browser --data-dir $scratch
```

For automation, `python start.py --no-browser --data-dir $scratch` runs just the
backend and prints the loopback URL. A port argument alone also requests the
backend. Use `--port 9000` for a specific port or `--port 0` for an ephemeral
one. Without an explicit port, the backend reads `PORT`, then tries 8787–8794.
Browser development uses synthetic data and does not require an Electron token.

### Desktop launch token

Electron passes a fresh [`AQUA_LAUNCH_TOKEN`](development.md#environment-variables)
through the child environment.
It adds `X-Aqua-Launch-Token` only to requests for the exact backend origin.
All pages, assets and APIs require that token except `/api/health` and
`/api/ready`. Keep it out of URLs, command lines, logs and responses.
The bundled service rejects browser mode and exits without a launch token.

### Local HTTP trust boundary and CORS

The backend accepts only `Host: 127.0.0.1` or `Host: localhost`, with an
optional valid TCP port. Other and lookalike hostnames are rejected before
health/readiness handling, launch-token authentication, or application routes.
This complements loopback-only socket binding and prevents an arbitrary Host
header from being treated as part of the desktop application origin.

The packaged Electron UI is served by this FastAPI process and loaded from the
same loopback origin as its API. The backend therefore does not enable CORS or
emit `Access-Control-Allow-Origin`/credential permissions. Cross-origin API
access is intentionally unavailable; Electron should navigate to the backend
URL rather than a `file://` or separately hosted renderer. Source-browser
development follows the same same-origin model, so there is no broad CORS
development exception to accidentally carry into a desktop release.

### Runtime data directory

Electron stores settings, jobs and edited resources under its per-user data
directory. For a source launch, redirect these writes to a dedicated directory
with the launcher option below. Browser-only development otherwise defaults
to the workspace.

```powershell
python start.py --data-dir "C:\path\to\AquaEssenceData"
```

Alternatively set the [environment variable](development.md#environment-variables)
before launching from source.

```powershell
$env:AQUA_APP_DATA_DIR="C:\path\to\AquaEssenceData"
python start.py
```

The selected directory contains:

```text
AquaEssenceData/
├── data/aqua_essence.db
├── settings/user_settings.json
├── jobs/
├── logs/
└── resources/
    ├── data/source/
    └── examples/demo/matching/
```

Frontend assets, solver code, and bundled reference tables continue to load
from the application directory. When a separate runtime directory is used,
bundled CSVs that the UI can edit are copied once into `resources/data/` and
settings point to those writable copies. Existing copies are never overwritten,
so application upgrades do not erase user edits. External files explicitly
selected by the user remain in place. Electron passes its `userData` directory to the backend.

### Real-process host test harness

Desktop-shell and packaging tests can reuse `BackendProcessHarness` from
`backend.process_harness`. It launches the real `start.py` entry point on a
dynamically allocated loopback port, waits for `/api/ready`, supplies a fresh
launch token through the child environment, and performs bounded graceful and
forced shutdown. A writable application-data directory is mandatory:

```python
from backend.process_harness import BackendProcessHarness

with BackendProcessHarness(temporary_user_data_directory) as backend:
    response = backend.request("/api/settings")
    assert response.status == 200
```

Use `restart()` to verify a second launch against the same data root. Startup
exceptions include the backend's bounded output tail and exit code for useful
CI diagnostics; capability tokens are redacted and are never added to command
lines, URLs, or captured output. The harness disables child bytecode writes,
passes `--data-dir`, uses no shell, and always escalates from the authenticated
shutdown endpoint to terminate/kill within bounded timeouts.

The directory can contain children's personal information and staff records.
See [Privacy and Data Retention](privacy-and-data-retention.md) before using
operational exports. Application-created jobs expire after 30 days and logs
after 14 days by default. Override these limits with the
[retention variables](development.md#environment-variables). Cleanup never deletes
source files or exports selected outside the application-data directory.

The database schema upgrades automatically at startup using explicit SQLite
versions and transactional migrations. Back up the database while the app is
stopped before a schema-changing application upgrade; downgrade attempts are
rejected without modifying the database. See
[Database Schema Migrations](database-schema-migrations.md) for the complete
upgrade, failure, and recovery contract.

Settings use atomic replacement and database writes use SQLite transactions so
an interrupted application write does not expose a partial logical update. See
[Persistence and Crash Safety](persistence-safety.md) for guarantees and limits.

## Synthetic checks

Use `python scripts/task.py pipeline --test` for an isolated source run.
See the [synthetic fixtures](synthetic-acceptance.md) for scenario coverage
and the [packaged checks](../packaging/electron/README.md#packaged-renderer-smoke)
for the desktop workflow.
