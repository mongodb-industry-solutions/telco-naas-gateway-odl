"""Run the deterministic fulfilment layer for local runs, in the foreground: the interface in contracts/fulfilment/v0/.

Usage (from the repo root):
  make fulfilment-stub                      # = uv run python -m services.fulfilment_stub   (:8640)
  uv run python -m services.fulfilment_stub --port 8640

The gateway reaches the fulfilment layer in use through FULFILMENT_URL (default http://127.0.0.1:8640, this layer); the
variable points the gateway at IBN's adapter instead, never at different code. Bound to 127.0.0.1: it has no credentials
to protect.
Exit codes: 0 stopped.
"""

from __future__ import annotations

import argparse
import sys

from services.fulfilment_stub.app import PORT, create_app


def main(argv: list[str] | None = None) -> int:
    import uvicorn

    parser = argparse.ArgumentParser(prog="services.fulfilment_stub", description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args(argv)
    print(f"fulfilment layer (simulated) on http://127.0.0.1:{args.port}: IBN's lifecycle over a synthetic inventory", flush=True)
    uvicorn.run(create_app(), host="127.0.0.1", port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
