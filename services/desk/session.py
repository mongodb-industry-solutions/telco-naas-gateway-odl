"""Session products, the baseline, and removal with its cascade.

- **The baseline** is the seed files plus the kept lines. A kept line is written to `.demo/products.kept.json`, found
  through the git common directory like the demo's lock, so the main checkout and the demo worktree share it; never
  to the seed files. It holds a snapshot of the line's products, their grants and their subscriptions: keep keeps
  everything the product owns except receipts.
- **Session lines** are the lines composed in a demo session (`origin.session_id`) and not kept. At Clear the panel asks
  keep or discard for each; Escape, or a Clear nobody answered (Ctrl+C, the auto-stop), means "ask me next time", and
  the next Set-up asks about every **leftover** (a Studio-made line that isn't kept, from any session).
- **Removal cascades** to the line's grants, subscriptions and quota windows. Receipts and deliveries are never
  touched: a receipt outlives its product (it carries the product's name and line). Each removal is a product_events
  record: `removed` (draft or validated), `deleted` (released), `discarded` (at Clear or a baseline).
- **Baseline** (`make baseline`, the desk's POST /baseline): every Studio-made line that isn't kept is discarded, each
  kept line restored to its snapshot, and the seed files' products, grants and subscriptions reloaded.

The functions take the database, a clock and the kept file's path, so tests run them on fakes. Run
as a module it is a command-line door to them, for tooling that sets up or clears a session around the desk:

  uv run python -m services.desk.session list [--session ID | --leftovers] [--json]
  uv run python -m services.desk.session keep LINE [LINE …] [--session ID]
  uv run python -m services.desk.session discard LINE [LINE …] [--session ID]
  uv run python -m services.desk.session baseline
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from bson import json_util

from services.desk.catalog import DeskError, event, line_products

KEPT_FILE = "products.kept.json"
JSON = json_util.RELAXED_JSON_OPTIONS.with_options(tz_aware=True, tzinfo=timezone.utc)
LAUNCHER = "operator (demo panel)"


def kept_path() -> Path:
    from ingest import demo_lock

    return demo_lock.demo_dir() / KEPT_FILE


def read_kept(path: Path) -> dict[str, dict]:
    """{line: {line, kept_at, session_id, products, grants, subscriptions}}; empty when there is no file yet."""
    try:
        data = json_util.loads(path.read_text(encoding="utf-8"), json_options=JSON)
    except (OSError, ValueError):
        return {}
    return {e["line"]: e for e in data.get("lines", [])}


def write_kept(path: Path, kept: dict[str, dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    body = {"_comment": "Kept product lines: the baseline beside the seed files. Written by the desk and "
                        "the demo panel; reloaded by make seed and make baseline. Never the seed files.",
            "lines": sorted(kept.values(), key=lambda e: e["line"])}
    tmp.write_text(json_util.dumps(body, json_options=json_util.RELAXED_JSON_OPTIONS, indent=2), encoding="utf-8")
    tmp.replace(path)


def studio_lines(db) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for p in db["products"].find({"origin.kind": "studio"}, {"_id": 0}):
        out.setdefault(p.get("product_line") or p["product_id"], []).append(p)
    return out


def summary(line: str, docs: list[dict], kept: dict) -> dict:
    origin = docs[0].get("origin") or {}
    return {"line": line, "name": docs[0]["name"].removesuffix(" (premium)"), "statuses": sorted({p["status"] for p in docs}),
            "session_id": origin.get("session_id"), "composed_at": origin.get("composed_at"), "kept": line in kept,
            "products": sorted(p["product_id"] for p in docs)}


def list_lines(db, path: Path, session: str | None = None, leftovers: bool = False) -> list[dict]:
    """This session's lines that aren't kept (`session`), or every leftover (`leftovers`), or every Studio line."""
    kept = read_kept(path)
    out = []
    for line, docs in sorted(studio_lines(db).items()):
        s = summary(line, docs, kept)
        if (leftovers or session) and s["kept"]:
            continue
        if session and s["session_id"] != session:
            continue
        out.append(s)
    return out


def purge(db, docs: list[dict], kind: str, actor: str, session: str, now: datetime, why: str) -> dict:
    """Remove the products and what they own (grants, subscriptions, quota windows); never receipts or deliveries."""
    pids = [p["product_id"] for p in docs]
    gids = [g["grant_id"] for g in db["grants"].find({"product_id": {"$in": pids}}, {"grant_id": 1})]
    counts = {
        "grants": db["grants"].delete_many({"product_id": {"$in": pids}}).deleted_count,
        "subscriptions": db["subscriptions"].delete_many({"product_id": {"$in": pids}}).deleted_count,
        "quota_windows": db["quota_windows"].delete_many({"$or": [{"product_id": {"$in": pids}}, {"grant_id": {"$in": gids}}]}).deleted_count,
    }
    for p in docs:
        db["products"].delete_one({"product_id": p["product_id"]})
        event(db, p, kind, actor, session, now, frm=p["status"], detail={"why": why, **counts})
    return counts


def remove(db, path: Path, line: str, actor: str, session: str, now: datetime) -> dict:
    """The Studio's Delete: any line composed here, at any status, with its cascade. A kept line leaves the kept
    file too: deleting is deliberate, and the baseline follows."""
    docs = line_products(db, line)
    if not docs:
        raise DeskError(404, f"No product line {line}.")
    if any((p.get("origin") or {}).get("kind") != "studio" for p in docs):
        raise DeskError(409, "Seeded products are read-only in the Studio: their truth is the seed files.")
    released = any(p["status"] not in ("draft", "validated") for p in docs)
    counts = purge(db, docs, "deleted" if released else "removed", actor, session, now,
                   "deleted in the Studio" if released else "removed in the Studio before it was released")
    kept = read_kept(path)
    if kept.pop(line, None) is not None:
        write_kept(path, kept)
    return {"ok": True, "line": line, "removed": [p["product_id"] for p in docs], **counts}


def keep(db, path: Path, lines: list[str], actor: str, session: str, now: datetime) -> dict:
    """Keep each line in the baseline: a snapshot of its products, grants and subscriptions in the kept file, and
    `origin.kept_at` on its products ("composed in the Studio on …, kept")."""
    kept = read_kept(path)
    done = []
    for line in lines:
        docs = line_products(db, line)
        if not docs or any((p.get("origin") or {}).get("kind") != "studio" for p in docs):
            raise DeskError(404, f"No Studio product line {line} to keep.")
        for p in docs:
            p["origin"] = {**p["origin"], "kept_at": now}
            db["products"].update_one({"product_id": p["product_id"]}, {"$set": {"origin.kept_at": now}})
            event(db, p, "kept", actor, session, now, detail={"why": "kept in the baseline"})
        pids = [p["product_id"] for p in docs]
        kept[line] = {"line": line, "kept_at": now, "session_id": docs[0]["origin"].get("session_id"), "products": docs,
                      "grants": list(db["grants"].find({"product_id": {"$in": pids}}, {"_id": 0})),
                      "subscriptions": list(db["subscriptions"].find({"product_id": {"$in": pids}}, {"_id": 0}))}
        done.append(line)
    write_kept(path, kept)
    return {"ok": True, "kept": done}


def discard(db, path: Path, lines: list[str], actor: str, session: str, now: datetime) -> dict:
    """Discard lines at Clear (or Set-up's leftovers): removed with their cascade; a kept line is never discarded."""
    kept = read_kept(path)
    done = []
    for line in lines:
        if line in kept:
            continue
        docs = [p for p in line_products(db, line) if (p.get("origin") or {}).get("kind") == "studio"]
        if docs:
            purge(db, docs, "discarded", actor, session, now, "discarded at the end of a session")
            done.append(line)
    return {"ok": True, "discarded": done}


def restore(db, entry: dict, replace: bool) -> int:
    """Put a kept line back: its products, grants and subscriptions. `replace` restores the snapshot over what is
    there (baseline); without it only what is missing is inserted (make seed never overrides a line's live state)."""
    n = 0
    for coll, key in (("products", "product_id"), ("grants", "grant_id"), ("subscriptions", "subscription_id")):
        for doc in entry.get(coll, []):
            if db[coll].find_one({key: doc[key]}, {"_id": 1}) is None:
                db[coll].insert_one(dict(doc))
                n += 1
            elif replace:
                db[coll].replace_one({key: doc[key]}, dict(doc))
                n += 1
    return n


def baseline(db, path: Path, actor: str, session: str, now: datetime, reseed: bool = True) -> dict:
    """Back to the baseline without a Clear: every Studio line that isn't kept discarded, every kept line restored to
    its snapshot, and (reseed) the seed files' products, grants, subscriptions, partner orders and buyers reloaded
    (the principals too, so a session's suspensions and policy changes end with it; an event only where the
    reload changes a principal's state, credential_events otherwise untouched)."""
    kept = read_kept(path)
    discarded = []
    for line, docs in sorted(studio_lines(db).items()):
        if line not in kept:
            purge(db, docs, "discarded", actor, session, now, "discarded by a reset to the baseline")
            discarded.append(line)
    restored = {line: restore(db, entry, replace=True) for line, entry in kept.items()}
    # Access the desk granted in a session (requests, approvals, production grants) goes with it, unless it is
    # on a kept line (kept with its snapshot); the seed files' grants are reloaded below
    kept_products = [p["product_id"] for entry in kept.values() for p in entry.get("products", [])]
    withdrawn = db["grants"].delete_many({"session_id": {"$exists": True}, "product_id": {"$nin": kept_products}}).deleted_count
    # A partner's orders placed in a session go with the grants they made, unless every item is on a kept line
    orders = [o["order_id"] for o in db["partner_orders"].find({"session_id": {"$exists": True}}, {"_id": 0, "order_id": 1, "items": 1})
              if not all(i.get("product_id") in kept_products for i in o["items"])]
    orders_withdrawn = db["partner_orders"].delete_many({"order_id": {"$in": orders}}).deleted_count if orders else 0
    reloaded, principals = {}, {"restored": [], "policy_reset": [], "deregistered": []}
    if reseed:
        from services.desk.principals import deregister_registered, reconcile_seeded
        from sim.seeds import COLLECTIONS, load_collection, read_seed

        principals = {**reconcile_seeded(db, read_seed("buyers"), actor, session, now),
                      "deregistered": deregister_registered(db, actor, session, now)}
        for name in ("products", "grants", "subscriptions", "partner_orders", "buyers", "sites"):
            reloaded[name] = load_collection(db[name], read_seed(name), COLLECTIONS[name])
        # Site orders are a session's: they go with it, and what they committed is released (receipts stay)
        db["site_orders"].delete_many({})
        db["sessions"].delete_many({})  # and the QoD sessions on them, with their reservations
        db["reservations"].delete_many({})
        db["capacity_budgets"].update_many({}, {"$set": {"committed": 0}})
        reloaded["capacity_budgets"] = load_collection(db["capacity_budgets"], read_seed("capacity_budgets"), COLLECTIONS["capacity_budgets"])
    return {"ok": True, "discarded": discarded, "restored": sorted(restored), "grants_withdrawn": withdrawn,
            "orders_withdrawn": orders_withdrawn, "reloaded": reloaded, "principals": principals}


# -- the launcher's door ---------------------------------------------------------------------------------------------

def _db():
    from pymongo import MongoClient

    from sim.kafka import load_env

    load_env()
    return MongoClient(os.environ["MONGODB_URI"], tz_aware=True, appname="agent-gateway-demo/desk-session")[
        os.environ.get("MONGODB_DB", "gateway")]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="services.desk.session", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    ls = sub.add_parser("list", help="this session's lines (--session), every leftover (--leftovers), or every Studio line")
    ls.add_argument("--session")
    ls.add_argument("--leftovers", action="store_true")
    ls.add_argument("--json", action="store_true")
    for name in ("keep", "discard"):
        c = sub.add_parser(name)
        c.add_argument("lines", nargs="+")
        c.add_argument("--session", default="launcher")
    sub.add_parser("baseline", help="discard what isn't kept, restore the kept lines, reload the seed files")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    db, path, now = _db(), kept_path(), datetime.now(timezone.utc)
    try:
        if args.cmd == "list":
            rows = list_lines(db, path, args.session, args.leftovers)
            if args.json:
                print(json_util.dumps(rows, json_options=json_util.RELAXED_JSON_OPTIONS))
            else:
                for r in rows:
                    print(f"{r['line']:<28} {r['name']:<32} {'/'.join(r['statuses']):<20} session {r['session_id']}"
                          + (" · kept" if r["kept"] else ""))
                print(f"{len(rows)} line(s)")
        elif args.cmd == "keep":
            print(json.dumps(keep(db, path, args.lines, LAUNCHER, args.session, now)))
        elif args.cmd == "discard":
            print(json.dumps(discard(db, path, args.lines, LAUNCHER, args.session, now)))
        else:
            out = baseline(db, path, "operator (make baseline)", "baseline", now)
            print(f"baseline: discarded {out['discarded'] or 'nothing'}; kept product lines restored {out['restored'] or 'none'}; "
                  f"seed files reloaded")
    except DeskError as e:
        print(f"session: {e.reason}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
