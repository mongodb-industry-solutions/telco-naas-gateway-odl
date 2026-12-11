"""Run the desk in the foreground: the Studio's write path, and the only writer of products and product_events.

Usage (from the repo root):
  make desk                                         # = uv run python -m services.desk   (:8900)
  uv run python -m services.desk --port 8900 --session dev

Writes with MONGODB_URI (the writing credential); the console, which calls it, keeps MONGODB_URI_READONLY. Validate
reads the processors' state as the console does (MONGODB_URI_READONLY, ASP_WORKSPACE_URI); without them every
pipeline check says it can't vouch. The
session id (`--session`, else AGW_SESSION, else dev) tags what is composed, so a demo's Clear can ask keep or
discard. A partner's TMF931 order is answered to its listener through the simulated partner sink
(PARTNER_SINK_URL; without it nothing leaves the machine). Exit codes: 0 stopped · 2 configuration.
"""

from __future__ import annotations

import argparse
import os
import sys

PORT = 8900


def main(argv: list[str] | None = None) -> int:
    import uvicorn
    from pymongo import MongoClient

    from services.dashboard.data.ops import workspace_client, workspace_processors
    from services.desk.app import create_app
    from sim.kafka import load_env

    parser = argparse.ArgumentParser(prog="services.desk", description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--session", default=None, help="the demo session the desk composes in (default AGW_SESSION, else dev)")
    args = parser.parse_args(argv)

    load_env()
    if not os.environ.get("MONGODB_URI"):
        print("config: missing in .env: MONGODB_URI", file=sys.stderr)
        return 2
    session = args.session or os.environ.get("AGW_SESSION") or "dev"
    db = MongoClient(os.environ["MONGODB_URI"], tz_aware=True, appname="agent-gateway-demo/desk")[
        os.environ.get("MONGODB_DB", "gateway")]
    db["product_events"].create_index([("product_line", 1), ("at", -1)], name="product_line_at")
    db["product_events"].create_index([("event_id", 1)], unique=True, name="event_id_1")
    db["partner_orders"].create_index([("order_id", 1)], unique=True, name="order_id_1")
    workspace = None
    if os.environ.get("ASP_WORKSPACE_URI") and os.environ.get("MONGODB_URI_READONLY"):
        asp = workspace_client("agent-gateway-demo/desk")  # one connection, read when Validate runs
        workspace = lambda: workspace_processors(force=True, client=asp)  # noqa: E731
    print(f"desk on http://127.0.0.1:{args.port} · session {session} · database {db.name}"
          + ("" if workspace else " · no ASP workspace: Validate can't vouch for the pipelines"), flush=True)
    uvicorn.run(create_app(db, session, workspace=workspace), host="127.0.0.1", port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
