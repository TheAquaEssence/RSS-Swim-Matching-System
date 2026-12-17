"""Launch Electron by default. Browser mode is for source development only."""

import argparse
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Launch the Aqua Essence desktop app")
    parser.add_argument("legacy_port", nargs="?", type=int, help="specific localhost port (legacy syntax)")
    parser.add_argument("--port", dest="explicit_port", type=int, help="localhost port; use 0 for a random available port")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dev-browser", action="store_true", help="open a browser for source development")
    mode.add_argument("--nb", "--no-browser", action="store_true", help="run only the local backend")
    parser.add_argument(
        "--data-dir",
        type=Path,
        help="writable root for the database, settings, jobs, and logs",
    )
    args = parser.parse_args(argv)
    if args.legacy_port is not None and args.explicit_port is not None:
        parser.error("specify the port either positionally or with --port, not both")
    args.port = args.explicit_port if args.explicit_port is not None else args.legacy_port
    return args


def launch_desktop(data_dir: Path | None) -> int:
    desktop = Path(__file__).resolve().parent / "desktop"
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm or not (desktop / "node_modules" / "electron").is_dir():
        print("Install Node.js and run npm --prefix desktop ci to start Electron.", file=sys.stderr)
        return 1
    env = os.environ.copy()
    env.setdefault("AQUA_PYTHON_EXECUTABLE", sys.executable)
    if data_dir is not None:
        env["AQUA_USER_DATA"] = str(data_dir.expanduser().resolve())
    elif env.get("AQUA_APP_DATA_DIR"):
        env.setdefault("AQUA_USER_DATA", str(Path(env["AQUA_APP_DATA_DIR"]).expanduser().resolve()))
    return subprocess.call([npm, "start"], cwd=desktop, env=env)


def main(argv=None):
    raw_args = list(sys.argv[1:] if argv is None else argv)

    # PyInstaller directory-mode builds use this same executable for the
    # isolated CP-SAT worker. Dispatch before importing the FastAPI server.
    from backend.solver_worker import is_solver_worker_invocation, run_solver_worker

    if is_solver_worker_invocation(raw_args):
        return run_solver_worker(raw_args)

    from backend.launch_auth import launch_token_from_environment

    args = parse_args(raw_args)
    token = launch_token_from_environment()
    if getattr(sys, "frozen", False) and not token:
        return 2  # Only the desktop host starts the packaged service.
    if token and args.dev_browser:
        return 2
    if not token and not args.dev_browser and not args.nb and args.port is None:
        return launch_desktop(args.data_dir)

    if args.data_dir is not None:
        os.environ["AQUA_APP_DATA_DIR"] = str(args.data_dir.expanduser().resolve())

    # Ensure workspace root is on sys.path so all imports resolve
    workspace = os.path.dirname(os.path.abspath(__file__))
    if workspace not in sys.path:
        sys.path.insert(0, workspace)

    from backend.server import LOOPBACK_HOST, app, find_listen_port
    import uvicorn

    port = find_listen_port(args.port)
    url = f"http://{LOOPBACK_HOST}:{port}/"
    print(f"Starting Aqua Essence on {url}")

    if args.dev_browser:
        import webbrowser
        threading.Timer(1.0, webbrowser.open, args=[url]).start()

    uvicorn.run(app, host=LOOPBACK_HOST, port=port, log_level="warning")


if __name__ == "__main__":
    raise SystemExit(main())
