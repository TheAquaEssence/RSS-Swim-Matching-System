# Architecture

## Product boundary

The matching boundary is one supplied time slot with fixed swimmer groups and
an available instructor pool. The app assigns instructors; it does not create
groups or shifts. See the [product contract](product-contract.md) for confirmed
requirements and the distinction between target behavior and current gaps.

Aqua Essence is a local-first Windows desktop application. Electron packages
the built React and TypeScript workspace and manages a bundled FastAPI and matching backend; it
does not reimplement matching logic in Node.js.

```text
Electron main process
├── sandboxed renderer and validated preload bridge
└── bundled FastAPI process on 127.0.0.1
    ├── API routers and application services
    ├── SQLite/settings/job storage in the local data folder
    ├── Explanation APIs and allowlisted React assets
    └── isolated solver worker
```

Electron is the staff interface and the default source launcher.
Run the [renderer build](../renderer/README.md) before starting Electron.
The standalone source service supports API automation without a UI.
The packaged application supplies a random loopback port, per-launch
capability token and application-data root.

## Runtime sequence

1. Electron selects an available loopback port and creates a launch token.
2. It resolves the [data folder](work-pc-setup.md), checks that it is writable,
   and starts the frozen backend with it. A blocked folder stops startup.
3. Electron polls `/api/ready` and creates the renderer only after readiness.
4. The renderer loads from the backend origin; authenticated requests receive
   the launch-token header in the trusted Electron boundary.
5. A generation request is validated and delegated to `GenerationService`.
6. `SolverRunner` launches the solver worker with a bounded timeout.
7. The worker writes the validated result and known report artifacts into its
   job directory.
8. FastAPI exposes only authenticated, allowlisted job artifacts and XAI data.
9. Closing the final window requests graceful shutdown, then uses bounded
   terminate/kill fallback for backend and solver children.

## Backend

The [application factory](../backend/server.py) wires
[services and state](../backend/application.py) into [routers](../backend/routers/)
and [explainability routes](../backend/xai_router.py).
[Request validation](../backend/request_validation.py) runs before any write
or job launch. Invalid JSON, fields or types return 400 without echoing values.
Unsupported media types return 415. File uploads use multipart forms.

See [GenerationRequest](../backend/routers/generation.py) for the typed payload,
[history tests](../backend/tests/test_history_sources.py) for source selection
and [mutation tests](../backend/tests/test_mutating_routes.py) for failure behavior.
Empty database selections use no history. Keep legacy bodyless requests distinct
from an explicit source selection.

Core services are separated by responsibility:

- `GenerationService` validates settings and orchestrates jobs.
- `SolverRunner` owns worker invocation, timeout, and process cleanup.
- `StorageService` owns path containment, settings persistence, and file I/O.
- `ResourceProvisioner` copies editable bundled resources into user data.
- Repository services keep database access behind narrow interfaces.
- `result_files.py` maps known result artifacts to authenticated URLs.

## Solver

[Generation](../backend/services/generation_service.py) validates the reviewed
choice before it starts the [isolated worker](../backend/solver_worker.py).
The worker owns [fixed-roster matching](matching-process-rules-and-guidelines.md)
and [optimization](CP_SAT_specification.md). It validates the combined
result. The process boundary contains crashes and permits bounded timeouts.

## Persistence

All installed-mode writes stay beneath the supplied application-data root:

```text
%LOCALAPPDATA%\AquaEssence\   (or the deployed folder)
├── data/aqua_essence.db
├── settings/user_settings.json
├── resources/
├── jobs/
├── logs/
└── temp/   (backend temporary files)
```

The same folder is Electron's `userData`, so Chromium's cache is there too.

SQLite uses ordered transactional migrations through `PRAGMA user_version`.
Settings use atomic replacement. Job and log cleanup is restricted to
application-owned paths and skips symlinks and malformed entries. Detailed
contracts are in [database-schema-migrations.md](database-schema-migrations.md),
[persistence-safety.md](persistence-safety.md), and
[privacy-and-data-retention.md](privacy-and-data-retention.md).

## Security boundary

- Backend sockets bind only to `127.0.0.1`.
- Host headers are restricted to loopback names.
- Desktop requests require the per-launch token for all pages, assets and APIs
  except `/api/health` and `/api/ready`.
- Renderer Node integration is disabled; context isolation and sandboxing are
  enabled.
- Navigation, popups, downloads, and file dialogs use validated allowlists.
- The packaged UI and API share one origin; broad CORS permissions are not
  enabled.
- Responses include CSP and defensive browser headers.

## External integrations

The separately versioned
[Jackrabbit Exporter](https://github.com/TheAquaEssence/jackrabbit-exporter)
integrates through a versioned JSON bundle containing CSV payloads. Aqua
Essence owns contract validation, conversion, and database import; it has no
runtime dependency on extension source code.
