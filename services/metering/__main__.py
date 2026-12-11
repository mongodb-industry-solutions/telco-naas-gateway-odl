"""Run metering in the foreground: rebuild yesterday's and today's usage rollups every 60 s.

Usage (from the repo root):
  make metering                                            # = uv run python -m services.metering
  uv run python -m services.metering --once                # one pass, then exit
  uv run python -m services.metering --day 2026-10-30      # rebuild one day, then exit
  uv run python -m services.metering --all                 # rebuild every day in the ledger, then exit

On start it also builds any day in the ledger that has no rollups. Writes only `usage_rollups` (and creates its
indexes and the receipts' `ts` index); reads receipts. Needs MONGODB_URI and MONGODB_DB in .env.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime, timezone

from services.metering.rollups import INTERVAL_S, ensure_indexes, ledger_days, missing_days, rebuild, recent_days
from sim.kafka import load_env


def say(result: dict, took: float) -> None:
    if result.get("skipped"):
        print(f"metering: {result['day']} skipped ({result['skipped']})", flush=True)
        return
    print(f"metering: {result['day']} {result['rollups']} rollups as of {result['as_of']:%H:%M:%S}"
          f"{f', {result['removed']} removed' if result['removed'] else ''} ({took:.1f} s)", flush=True)


def run(db, days: list[str]) -> None:
    for day in days:
        t = time.monotonic()
        say(rebuild(db, day, datetime.now(timezone.utc)), time.monotonic() - t)


def main(argv: list[str] | None = None) -> int:
    from pymongo import MongoClient

    parser = argparse.ArgumentParser(prog="services.metering", description=__doc__.splitlines()[0])
    once = parser.add_mutually_exclusive_group()
    once.add_argument("--once", action="store_true", help="one pass over yesterday and today, then exit")
    once.add_argument("--day", help="rebuild one UTC day (YYYY-MM-DD), then exit")
    once.add_argument("--all", action="store_true", help="rebuild every day in the ledger, then exit")
    args = parser.parse_args(argv)

    load_env()
    if not os.environ.get("MONGODB_URI"):
        print("config: missing in .env: MONGODB_URI", file=sys.stderr)
        return 2
    db = MongoClient(os.environ["MONGODB_URI"], tz_aware=True, appname="agent-gateway-demo/metering")[
        os.environ.get("MONGODB_DB", "gateway")]
    ensure_indexes(db)
    if args.day:
        run(db, [args.day])
        return 0
    if args.all:
        run(db, ledger_days(db))
        return 0
    recent = recent_days(datetime.now(timezone.utc))
    run(db, [d for d in missing_days(db) if d not in recent])  # a first start backfills the ledger
    try:
        while True:
            run(db, recent_days(datetime.now(timezone.utc)))
            if args.once:
                return 0
            time.sleep(INTERVAL_S)
    except KeyboardInterrupt:
        print("metering: stopped", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
