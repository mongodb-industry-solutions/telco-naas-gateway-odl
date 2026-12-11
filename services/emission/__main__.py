"""Run the emission service in the foreground (a working-session process, like the lag observer).

Usage (from the repo root):
  make emission                                       # = uv run python -m services.emission
  uv run python -m services.emission --from-now       # discard the saved resume token and start at now

Watches `subscriber_facts` (pre- and post-images) and resumes from the token in `<db>.stream_offsets` (_id
"emission"); with no token it starts at now: no backfill. A sweeper thread re-evaluates held deliveries, sends retries
when due, ends expired subscriptions and sends subscription-ended (every SWEEP_S). Callbacks go to PARTNER_SINK_URL
(the simulated partner sink) when set, at each declared callback's path.

Writes deliveries, receipts, subscriptions (counters, endings), quota windows and its offset with MONGODB_URI; reads
the processors' state with MONGODB_URI_READONLY and ASP_WORKSPACE_URI, as the answer service does.
Exit codes: 0 stopped · 2 configuration or an unusable resume token.
"""

from __future__ import annotations

import argparse
import os
import sys
import threading
from datetime import datetime, timezone

SWEEP_S = 1.0
UNRESUMABLE = {280, 286}  # the resume token is no longer in the oplog


def main(argv: list[str] | None = None) -> int:
    from pymongo import MongoClient
    from pymongo.errors import OperationFailure

    from services.answer.readiness import Workspace
    from services.dashboard.data.ops import workspace_client, workspace_processors
    from services.emission.emitter import NAME, OFFSETS, Emission, http_post
    from sim.estate import COLLECTION
    from sim.kafka import load_env

    for stream in (sys.stdout, sys.stderr):  # its lines carry arrows: never die on a cp1252 console
        stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="services.emission", description=__doc__.splitlines()[0])
    parser.add_argument("--from-now", action="store_true", help="discard the saved resume token")
    args = parser.parse_args(argv)

    load_env()
    missing = [n for n in ("MONGODB_URI", "MONGODB_URI_READONLY", "ASP_WORKSPACE_URI") if not os.environ.get(n)]
    if missing:
        print(f"config: missing in .env: {', '.join(missing)}", file=sys.stderr)
        return 2
    db = MongoClient(os.environ["MONGODB_URI"], tz_aware=True, appname=f"agent-gateway-demo/{NAME}")[
        os.environ.get("MONGODB_DB", "gateway")]
    asp = workspace_client(f"agent-gateway-demo/{NAME}")
    workspace = Workspace(lambda: workspace_processors(force=True, client=asp))
    workspace.refresh()
    workspace.start()
    sink = os.environ.get("PARTNER_SINK_URL") or None
    emission = Emission(db, workspace.snapshot, http_post(), sink_base=sink)
    emission.ensure_indexes()
    offsets = db[OFFSETS]
    if args.from_now:
        offsets.delete_one({"_id": NAME})
    saved = offsets.find_one({"_id": NAME})
    stop = threading.Event()

    def sweep():
        while not stop.wait(SWEEP_S):
            try:
                for line in emission.tick():
                    print(line, flush=True)
                offsets.update_one({"_id": NAME}, {"$set": {"alive_at": datetime.now(timezone.utc)}}, upsert=True)
            except Exception as e:  # noqa: BLE001 — logged, retried on the next sweep
                print(f"sweep: {type(e).__name__}: {str(e)[:200]}", file=sys.stderr, flush=True)

    threading.Thread(target=sweep, name="emission-sweeper", daemon=True).start()
    print(f"{NAME}: watching {db.name}.{COLLECTION} ({'resuming from saved token' if saved and saved.get('token') else 'from now'}) "
          f"· callbacks → {sink or 'the declared URLs'}", flush=True)
    try:
        with db[COLLECTION].watch(
            [{"$match": {"operationType": "update"}}],
            full_document="whenAvailable",
            full_document_before_change="whenAvailable",
            resume_after=saved["token"] if saved and saved.get("token") else None,
        ) as stream:
            for change in stream:
                for line in emission.handle(change):
                    print(line, flush=True)
                offsets.update_one({"_id": NAME}, {"$set": {"token": stream.resume_token, "updated_at": datetime.now(timezone.utc)}},
                                   upsert=True)
    except OperationFailure as e:
        if e.code in UNRESUMABLE:
            print(f"{NAME}: saved resume token is no longer in the oplog ({e.code}); restart with --from-now", file=sys.stderr)
            return 2
        raise
    except KeyboardInterrupt:
        print(f"{NAME}: stopped", flush=True)
    finally:
        stop.set()
        workspace.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
