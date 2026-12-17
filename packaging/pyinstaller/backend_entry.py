"""Windowless entry point shared by the packaged backend and solver worker."""

import os
import sys

from start import main


if __name__ == "__main__":
    # Windowed builds can start without streams. Uvicorn inspects isatty()
    # while configuring logging, even with console output disabled.
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    raise SystemExit(main())
