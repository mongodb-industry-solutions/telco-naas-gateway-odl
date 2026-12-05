"""Reference seeds: buyers, products, grants, source dependencies and the field registry.

Usage (from the repo root):
  make seed                               # = uv run python -m sim.seeds load   (estate + reference seeds)
  uv run python -m sim.seeds load --dry-run   # validate and print what would change; write nothing

The files in `seed/*.json` are the source of truth for reference data. Each document is validated
against its schema, then written with `replace_one(upsert)` by its business id, so edits to a seed file
apply on the next load. The estate (`subscriber_facts`) keeps its own `$setOnInsert` rule (sim/estate.py)
and is never overwritten.

Re-seed vs reset:
- `make seed` protects Studio-made products: a product already in the database with `origin.kind: studio`
  (composed at the desk) or whose `release.based_on` is set (the earlier rule) is skipped, and said so.
- A seed withdrawn from the files is removed once (WITHDRAWN), unless the Studio has made it its own: the
  seeded Device Swap left the seeds because it is composed live.
- The kept lines (`.demo/products.kept.json`) load after the files: what is missing is put back.
- A cold start archives these collections by rename (`<name>__pre_<reset_id>`, with the ledger and the estate) and
  reloads them from the files with `load_collection`, which removes Call Forwarding Signal on purpose, because the
  narrative builds it live in every run. A cold start that keeps the Studio's work also restores the kept lines'
  snapshots (`.demo/products.kept.json`); their partner orders aren't carried.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone

from bson import json_util
from jsonschema import Draft7Validator

from sim.kafka import REPO_ROOT, load_env

SEED_DIR = REPO_ROOT / "seed"

# collection -> business id field (unique index; the replace key)
COLLECTIONS = {
    "buyers": "buyer_id",
    "source_dependencies": "dependency_id",
    "field_registry": "field_id",
    "products": "product_id",
    "grants": "grant_id",
    "subscriptions": "subscription_id",  # built by services/answer/subscriptions.py's subscription_document
    "line_whitelist": "subscriber_id",  # the number rule's whitelisted numbers (the narrative set), by id and number hash
    "partner_orders": "order_id",  # the channel partner's TMF931 orders (the seeded grants' tmf931:<id> origins)
    "sites": "site_ref",  # the application's registered sites
    "capacity_budgets": "budget_id",  # the commercial allocation per area; `committed` is live state, kept on re-seed
}


# tz-aware UTC, like the database client (tz_aware=True): naive dates would never compare equal to stored
# ones, and every re-seed would report "replaced".
SEED_JSON = json_util.RELAXED_JSON_OPTIONS.with_options(tz_aware=True, tzinfo=timezone.utc)


def read_seed(collection: str) -> list[dict]:
    """Seed documents as Python objects (Extended JSON dates become tz-aware UTC datetimes)."""
    return json_util.loads((SEED_DIR / f"{collection}.json").read_text(encoding="utf-8"), json_options=SEED_JSON)


def validate(collection: str, docs: list[dict]) -> list[str]:
    schema = json.loads((REPO_ROOT / "schemas" / f"{collection}.schema.json").read_text(encoding="utf-8"))
    validator = Draft7Validator(schema, format_checker=Draft7Validator.FORMAT_CHECKER)
    problems = []
    for doc in docs:
        as_stored = json.loads(json_util.dumps(doc, json_options=json_util.RELAXED_JSON_OPTIONS))
        problems += [f"{collection}/{doc.get(COLLECTIONS[collection])}: {e.message}" for e in validator.iter_errors(as_stored)]
    return problems


def studio_made(existing: dict | None) -> bool:
    origin = (existing or {}).get("origin")  # a grant's origin is a string (desk, tmf931:…): only a product's is an object
    return bool(existing and ((origin.get("kind") == "studio" if isinstance(origin, dict) else False)
                              or (existing.get("release") or {}).get("based_on")))


# Seeds taken out of the files, by collection: removed by `load` unless the Studio composed a product of that id.
# The seeded Device Swap (validated, no grants) goes; Device Swap is composed live in the Studio.
# Alpenmarkt replaces Harbor Broadcast as the action buyer; its buyers and grants leave a database
# that has them (receipts naming them stay: they are the ledger).
WITHDRAWN = {"products": ("device-swap",), "buyers": ("org-harbor", "app-harbor-live"),
             "grants": ("g-harbor-qod-sbx", "g-harbor-qosp-sbx")}


def withdraw(collection, ids, key: str, dry_run: bool = False) -> int:
    gone = 0
    for doc_id in ids:
        existing = collection.find_one({key: doc_id}, {"_id": 0})
        if existing is None or studio_made(existing):
            continue
        gone += 1
        if not dry_run:
            collection.delete_one({key: doc_id})
    return gone


def load_collection(collection, docs: list[dict], key: str, dry_run: bool = False) -> dict:
    """Upsert each seed by its business id. Returns counts: inserted, replaced, unchanged, skipped_studio."""
    from pymongo import ASCENDING

    counts = {"inserted": 0, "replaced": 0, "unchanged": 0, "skipped_studio": 0}
    if not dry_run:
        collection.create_index([(key, ASCENDING)], unique=True, name=f"{key}_1")
    for doc in docs:
        existing = collection.find_one({key: doc[key]}, {"_id": 0})
        if collection.name == "products" and studio_made(existing):
            counts["skipped_studio"] += 1
            continue
        if collection.name == "capacity_budgets" and existing:  # what is committed is live state: a re-seed never frees it
            doc = {**doc, "committed": existing["committed"]}
        if existing == doc:
            counts["unchanged"] += 1
            continue
        counts["inserted" if existing is None else "replaced"] += 1
        if not dry_run:
            collection.replace_one({key: doc[key]}, doc, upsert=True)
    return counts


def main(argv: list[str] | None = None) -> int:
    from pymongo import MongoClient

    from sim import estate

    parser = argparse.ArgumentParser(prog="sim.seeds", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_load = sub.add_parser("load", help="estate initial sync, then reference seeds")
    p_load.add_argument("--dry-run", action="store_true", help="validate and report; write nothing")
    args = parser.parse_args(argv)

    seeds = {name: read_seed(name) for name in COLLECTIONS}
    problems = [p for name, docs in seeds.items() for p in validate(name, docs)]
    if problems:
        for p in problems:
            print(f"invalid {p}", file=sys.stderr)
        return 1

    load_env()
    uri = os.environ.get("MONGODB_URI")
    if not uri:
        print("config: missing in .env: MONGODB_URI", file=sys.stderr)
        return 2
    db_name = os.environ.get("MONGODB_DB", "gateway")
    db = MongoClient(uri, tz_aware=True, appname="agent-gateway-demo/sim.seeds")[db_name]

    if not args.dry_run:
        inserted, existing = estate.load(db[estate.COLLECTION], estate.ESTATE_SIZE, datetime.now(timezone.utc))
        print(f"seeded inserted={inserted} existing={existing} index={estate.INDEX_NAME} db={db_name}")
    for name, key in COLLECTIONS.items():
        c = load_collection(db[name], seeds[name], key, dry_run=args.dry_run)
        gone = withdraw(db[name], WITHDRAWN.get(name, ()), key, dry_run=args.dry_run)
        verb = "would load" if args.dry_run else "loaded"
        print(f"{verb} {name}: inserted={c['inserted']} replaced={c['replaced']} unchanged={c['unchanged']}"
              + (f" skipped_studio_made={c['skipped_studio']}" if c["skipped_studio"] else "")
              + (f" withdrawn={gone}" if gone else ""))
    # The kept product lines after the seed files: what is missing is put back, a product line's live state never
    # overridden (make baseline restores the snapshots)
    from services.desk.session import kept_path, read_kept, restore

    kept = read_kept(kept_path())
    if kept and not args.dry_run:
        n = sum(restore(db, entry, replace=False) for entry in kept.values())
        print(f"loaded kept lines: {', '.join(sorted(kept))} ({n} document(s) put back)")
    elif kept:
        print(f"would load kept lines: {', '.join(sorted(kept))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
