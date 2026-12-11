"""Run the ledger assistant on :8950; `make dashboard` starts it too.

Usage (from the repo root):
  uv run python -m services.assistant [--port 8950]

Reads its settings from the repo's .env (services/assistant/config.py), keeps its secrets out of the environment, and
prints no value.
"""

from __future__ import annotations

import argparse
import os
import sys


def main(argv: list[str] | None = None) -> int:
    import uvicorn

    from services.assistant.app import create_app
    from services.assistant.config import load

    parser = argparse.ArgumentParser(prog="services.assistant", description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8950)
    args = parser.parse_args(argv)
    settings = load()
    for name in ("MONGODB_DB", "ATLAS_CLUSTER_NAME"):  # not secret: the guard names the database and the cluster it allows
        if settings.values.get(name):
            os.environ.setdefault(name, settings.values[name])
    print(f"assistant: {'ready' if settings.ready else 'not configured (missing ' + ', '.join(settings.missing) + ')'}, "
          f"model {settings.model}, on http://127.0.0.1:{args.port}", flush=True)
    uvicorn.run(create_app(settings), host="127.0.0.1", port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
