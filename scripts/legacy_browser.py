"""Exercise one original UI smoke against a fresh, loopback-only synthetic service."""

import argparse
import logging
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
CHECKS = ("weekly", "review", "accessibility", "jackrabbit-evidence", "run-lifecycle", "swimmer-editor")


def run(check: str, directory: Path) -> None:
    # Even module-level paths and log handlers must point at the disposable profile.
    os.environ.update(AQUA_APP_DATA_DIR=str(directory), AQUA_RENDERER="legacy")
    sys.path.insert(0, str(ROOT))
    logging.disable(logging.INFO)
    import uvicorn
    from backend import server

    app = server.app
    if check in {"run-lifecycle", "swimmer-editor"}:
        from pytest import MonkeyPatch
        from backend.tests.roster_support import ready_run

        # The lifecycle smoke advances a browser clock through successive requests.
        services, _, _ = ready_run(directory / "synthetic", MonkeyPatch())
        app = server.create_app(services)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        host, port = sock.getsockname()
        service = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        thread = threading.Thread(target=service.run, kwargs={"sockets": [sock]})
        thread.start()
        try:
            deadline = time.monotonic() + 30
            while not service.started:
                if not thread.is_alive() or time.monotonic() >= deadline:
                    raise RuntimeError("Synthetic backend did not start")
                time.sleep(0.05)
            script = ROOT / "desktop" / "tests" / f"{check}.smoke.cjs"
            subprocess.run(
                ["node", str(script)], cwd=directory,
                env={**os.environ, "AQUA_SMOKE_URL": f"http://{host}:{port}/"}, check=True,
            )
        finally:
            service.should_exit = True
            thread.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("check", choices=CHECKS)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="aqua-legacy-") as folder:
        try:
            run(args.check, Path(folder))
        finally:
            # Release the Windows file handles before removing the temporary profile.
            logging.shutdown()
