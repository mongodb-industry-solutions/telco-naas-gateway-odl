"""Run the answer service in the foreground (a working-session process, like the receiver): the answers and the
CAMARA subscriptions API.

Usage (from the repo root):
  make answer                                       # = uv run python -m services.answer   (:8700)
  uv run python -m services.answer --port 8700

Writes receipts and quota windows with MONGODB_URI (the writing credential); reads the processors' state with
MONGODB_URI_READONLY and ASP_WORKSPACE_URI, as the console does. Needs them in .env (see env.example), and the
gateway's signing key (made by `make agents-env`): every caller authenticates with a token from its /oauth/token.
Its issuer is ANSWER_PUBLIC_URL, by default http://127.0.0.1:<port>.
Also runs the session sweeper (services/answer/sweeper.py): every 30 s it asks the fulfilment layer about each QoD session
past its granted end and receipts the end, with nobody reading it. This process only; the harness's in-process services
don't sweep.
Exit codes: 0 stopped · 2 configuration.
"""

from __future__ import annotations

import argparse
import os
import sys

PORT = 8700


def main(argv: list[str] | None = None) -> int:
    import uvicorn
    from pymongo import MongoClient

    from services.answer.app import AnswerService, create_app
    from services.answer.readiness import Workspace
    from services.answer.subscriptions import SubscriptionsAPI
    from services.answer.sweeper import Sweeper
    from services.dashboard.data.ops import workspace_client, workspace_processors
    from sim.kafka import load_env

    parser = argparse.ArgumentParser(prog="services.answer", description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args(argv)

    load_env()
    missing = [n for n in ("MONGODB_URI", "MONGODB_URI_READONLY", "ASP_WORKSPACE_URI") if not os.environ.get(n)]
    if missing:
        print(f"config: missing in .env: {', '.join(missing)}", file=sys.stderr)
        return 2
    from services.answer import auth, credentials

    if not auth.keys_path().exists():
        print(f"config: no gateway signing key at {auth.keys_path()}: run make agents-env", file=sys.stderr)
        return 2
    os.environ.setdefault("ANSWER_PUBLIC_URL", f"http://127.0.0.1:{args.port}")  # the tokens' issuer and audience
    db = MongoClient(os.environ["MONGODB_URI"], tz_aware=True, appname="agent-gateway-demo/answer")[
        os.environ.get("MONGODB_DB", "gateway")]
    asp = workspace_client("agent-gateway-demo/answer")  # one connection, kept: refreshed every 1.5 s
    workspace = Workspace(lambda: workspace_processors(force=True, client=asp))
    workspace.refresh()
    workspace.start()
    service = AnswerService(db, workspace.snapshot)
    service.ensure_indexes()
    sweeper = Sweeper(service)  # a session past its granted end is receipted with nobody reading it so the ledger always shows how it ended
    sweeper.start()
    subscriptions = SubscriptionsAPI(db, workspace.snapshot)
    subscriptions.ensure_indexes()
    credentials.ensure_indexes(db)
    from services.answer.contract import SERVED_APIS

    roots = ", ".join(f"/p/{{product_id}}{base}" for base in SERVED_APIS.values())
    print(f"answer service on http://127.0.0.1:{args.port}: {roots} and "
          f"/p/{{product_id}}/sim-swap-subscriptions/v0.3/subscriptions · tokens at {auth.issuer()}/oauth/token · "
          f"database {db.name}", flush=True)
    uvicorn.run(create_app(service, subscriptions), host="127.0.0.1", port=args.port, log_level="warning")
    sweeper.stop()
    workspace.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
