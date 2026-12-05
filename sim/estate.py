"""Simulated subscriber base: the initial sync that creates every fact record before events.

Usage (from the repo root):
  make seed                                       # = uv run python -m sim.estate load
  uv run python -m sim.estate load [--count N]    # idempotent: inserts missing records only
  uv run python -m sim.estate status              # read-only: count, index, narrative set
  uv run python -m sim.estate reset --yes         # cold reset: drops subscriber_facts
  uv run python -m sim.estate cluster-params      # CLUSTER-WIDE pre-image expiry (24 h): self-managed only

Needs MONGODB_URI and MONGODB_DB (default `gateway`) in .env (see env.example).

A seeded record holds identifiers and the legal basis; the narrative numbers in sim/baseline.py
also hold their initial history (SIM and device changes, roaming), as the operator's systems knew
it at switch-on, with as_of and never a merge_time. Everything after comes
from events. The record holds the number's hash; the number itself (sim/identity.py) never
enters the store.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone

from sim.baseline import baseline
from sim.identity import ESTATE_SIZE, NARRATIVE, msisdn, msisdn_hash, sha256, subscriber_id
from sim.kafka import load_env

COLLECTION = "subscriber_facts"
INDEX_NAME = "identifiers.msisdn_hash_1"
# changeStreamOptions.preAndPostImages.expireAfterSeconds. A *minimum* retention: images go
# with their oplog entry regardless. setClusterParameter is not available on Atlas (Unauthorized, verified
# 2026-10-09), where retention is bounded by the oplog window instead; `status` measures both.
PRE_IMAGE_EXPIRY_S = 24 * 3600

# One purpose, granted for everyone at load. Withdrawn/expired variety arrives with consent events.
PURPOSE = "dpv:FraudPreventionAndDetection"
LEGAL_BASIS = {"basis": "legitimate_interest", "status": "granted", "version": "lb-1"}


def fact_record(n: int, synced_at: datetime) -> dict:
    """The record the initial sync writes for subscriber n. `synced_at` is the load's clock reading."""
    sid = subscriber_id(n)
    return {
        "_id": sid,
        "identifiers": {
            "msisdn_hash": msisdn_hash(msisdn(n)),
            "current_iccid_hash": sha256(f"synthetic-iccid:{sid}:initial"),
        },
        "legal_basis": {PURPOSE: {**LEGAL_BASIS, "ts": synced_at}},
        "as_of": {},
        **baseline(n, synced_at),  # the narrative numbers' history (sim/baseline.py); every other record has none
    }


def load(collection, count: int, synced_at: datetime) -> tuple[int, int]:
    """Insert the records that are missing; never touch one that exists. Returns (inserted, existing)."""
    from pymongo import ASCENDING, UpdateOne

    if not 1 <= count <= ESTATE_SIZE:
        raise ValueError(f"count {count} outside 1..{ESTATE_SIZE}")
    collection.create_index([("identifiers.msisdn_hash", ASCENDING)], unique=True, name=INDEX_NAME)
    # Change-stream pre-/post-images: the lag observer (and emission) diff before/after to find arrivals.
    collection.database.command("collMod", collection.name, changeStreamPreAndPostImages={"enabled": True})
    ops = []
    for n in range(1, count + 1):
        record = fact_record(n, synced_at)
        record_id = record.pop("_id")
        ops.append(UpdateOne({"_id": record_id}, {"$setOnInsert": record}, upsert=True))
    inserted = collection.bulk_write(ops, ordered=False).upserted_count
    return inserted, count - inserted


def pre_image_expiry(admin) -> object:
    params = admin.command("getClusterParameter", "changeStreamOptions")["clusterParameters"][0]
    return params["preAndPostImages"]["expireAfterSeconds"]


def set_pre_image_expiry(admin, seconds: int = PRE_IMAGE_EXPIRY_S) -> None:
    """CLUSTER-WIDE. Fine on the dev cluster this demo owns; on the shared ist-prod, coordinate first."""
    admin.command("setClusterParameter", {"changeStreamOptions": {"preAndPostImages": {"expireAfterSeconds": seconds}}})


def status(collection) -> dict:
    indexes = collection.index_information()
    narrative_ids = [subscriber_id(n) for n in NARRATIVE]
    info = collection.database.command("listCollections", filter={"name": collection.name})["cursor"]["firstBatch"]
    options = info[0].get("options", {}) if info else {}
    return {
        "count": collection.count_documents({}),
        "unique_index": bool(indexes.get(INDEX_NAME, {}).get("unique")),
        "narrative_present": collection.count_documents({"_id": {"$in": narrative_ids}}),
        "narrative_total": len(narrative_ids),
        "pre_images": bool(options.get("changeStreamPreAndPostImages", {}).get("enabled")),
        "pre_image_expiry_s": pre_image_expiry(collection.database.client.admin),
        **retention(collection.database.client),
    }


def retention(client) -> dict:
    """What actually bounds pre-image storage: the oplog window and the pre-images held now."""
    local = client.local
    oplog = local.command("collStats", "oplog.rs")
    first = local["oplog.rs"].find({}, {"ts": 1}).sort("$natural", 1).limit(1).next()["ts"]
    last = local["oplog.rs"].find({}, {"ts": 1}).sort("$natural", -1).limit(1).next()["ts"]
    pre = client.config.command("collStats", "system.preimages")
    return {
        "oplog_max_mb": round(oplog.get("maxSize", 0) / 1e6),
        "oplog_window_h": round((last.time - first.time) / 3600, 1),
        "preimages": pre.get("count", 0),
        "preimages_kb": round(pre.get("size", 0) / 1e3, 1),
    }


def _collection():
    from pymongo import MongoClient

    uri = os.environ.get("MONGODB_URI")
    if not uri:
        raise RuntimeError("missing in .env: MONGODB_URI")
    db_name = os.environ.get("MONGODB_DB", "gateway")
    return MongoClient(uri, appname="agent-gateway-demo/sim.estate")[db_name][COLLECTION], db_name


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sim.estate", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_load = sub.add_parser("load", help="initial sync: insert missing fact records")
    p_load.add_argument("--count", type=int, default=ESTATE_SIZE)
    sub.add_parser("status", help="read-only check of the seeded base")
    p_reset = sub.add_parser("reset", help="drop subscriber_facts (cold reset)")
    p_reset.add_argument("--yes", action="store_true", help="confirm the drop")
    sub.add_parser("cluster-params", help=f"CLUSTER-WIDE: set pre-image expiry to {PRE_IMAGE_EXPIRY_S} s")
    args = parser.parse_args(argv)

    load_env()
    try:
        collection, db_name = _collection()
    except RuntimeError as e:
        print(f"config: {e}", file=sys.stderr)
        return 2

    if args.cmd == "load":
        inserted, existing = load(collection, args.count, datetime.now(timezone.utc))
        print(f"seeded inserted={inserted} existing={existing} index={INDEX_NAME} db={db_name}")
    elif args.cmd == "status":
        s = status(collection)
        print(
            f"status count={s['count']} unique_index={s['unique_index']} "
            f"narrative={s['narrative_present']}/{s['narrative_total']} pre_images={s['pre_images']} "
            f"pre_image_expiry_s={s['pre_image_expiry_s']} oplog_window_h={s['oplog_window_h']} "
            f"oplog_max_mb={s['oplog_max_mb']} preimages={s['preimages']} preimages_kb={s['preimages_kb']} db={db_name}"
        )
        ok = s["unique_index"] and s["narrative_present"] == s["narrative_total"] and s["pre_images"]
        return 0 if ok else 1
    elif args.cmd == "cluster-params":
        from pymongo.errors import OperationFailure

        admin = collection.database.client.admin
        before = pre_image_expiry(admin)
        try:
            set_pre_image_expiry(admin)
        except OperationFailure as e:
            if e.code != 13:  # Unauthorized
                raise
            print(
                "cluster-params: setClusterParameter is not available on Atlas (self-managed only). Pre-image "
                f"retention stays '{before}', i.e. bounded by the oplog window; see `status`.",
                file=sys.stderr,
            )
            return 1
        print(f"cluster-params preAndPostImages.expireAfterSeconds {before} -> {pre_image_expiry(admin)} (cluster-wide)")
    elif args.cmd == "reset":
        if not args.yes:
            print(f"refusing: would drop {db_name}.{COLLECTION}; re-run with --yes", file=sys.stderr)
            return 1
        collection.drop()
        print(f"dropped {db_name}.{COLLECTION}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
