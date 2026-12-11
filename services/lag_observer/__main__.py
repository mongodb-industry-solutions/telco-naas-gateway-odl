"""Run the lag observer in the foreground (a working-session process, like the ingest processor).

Usage (from the repo root):
  make lag-observer                                   # = uv run python -m services.lag_observer
  uv run python -m services.lag_observer --from-now   # discard the saved resume token and start at now

Resumes from the token saved in `<db>.stream_offsets` (_id "lag-observer"); with no token it starts at now
(no backfill). Needs MONGODB_URI and MONGODB_DB in .env.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone

from services.lag_observer.observer import NAME, OBSERVATIONS, OFFSETS, TTL_DAYS, handle
from sim.estate import COLLECTION
from sim.kafka import load_env

# Server errors meaning the resume token is no longer usable (history lost / not resumable).
UNRESUMABLE = {280, 286}


def main(argv: list[str] | None = None) -> int:
    from pymongo import MongoClient
    from pymongo.errors import OperationFailure

    parser = argparse.ArgumentParser(prog="services.lag_observer", description=__doc__.splitlines()[0])
    parser.add_argument("--from-now", action="store_true", help="discard the saved resume token")
    args = parser.parse_args(argv)

    load_env()
    if not os.environ.get("MONGODB_URI"):
        print("config: missing in .env: MONGODB_URI", file=sys.stderr)
        return 2
    db = MongoClient(os.environ["MONGODB_URI"], tz_aware=True, appname=f"agent-gateway-demo/{NAME}")[
        os.environ.get("MONGODB_DB", "gateway")
    ]
    observations, offsets = db[OBSERVATIONS], db[OFFSETS]
    observations.create_index("wall_time", expireAfterSeconds=TTL_DAYS * 86400, name="wall_time_ttl")
    observations.create_index([("subscriber_id", 1), ("wall_time", -1)], name="subscriber_wall_time")
    if args.from_now:
        offsets.delete_one({"_id": NAME})
    saved = offsets.find_one({"_id": NAME})
    print(f"{NAME}: watching {db.name}.{COLLECTION} ({'resuming from saved token' if saved else 'from now'})", flush=True)

    try:
        with db[COLLECTION].watch(
            [{"$match": {"operationType": "update"}}],
            full_document="whenAvailable",
            full_document_before_change="whenAvailable",
            resume_after=saved["token"] if saved else None,
        ) as stream:
            for change in stream:
                for line in handle(change, observations):
                    print(line, flush=True)
                offsets.update_one(
                    {"_id": NAME},
                    {"$set": {"token": stream.resume_token, "updated_at": datetime.now(timezone.utc)}},
                    upsert=True,
                )
    except OperationFailure as e:
        if e.code in UNRESUMABLE:
            print(f"{NAME}: saved resume token is no longer in the oplog ({e.code}); restart with --from-now", file=sys.stderr)
            return 2
        raise
    except KeyboardInterrupt:
        print(f"{NAME}: stopped", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
