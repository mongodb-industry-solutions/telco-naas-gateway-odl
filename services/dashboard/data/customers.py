"""The Customers and applications page's data, read-only.

- `customers(db)`: one tile per customer application: organisation, application, channel (direct, via a partner,
  internal), its agents with their pace, and the products enabled in each environment. The agents' pace is the fleet's
  own script (`sim.fleet`), not the running process's status: the tile says the same with the fleet stopped.
- `runtime(db)`: the latest fleet receipts across the applications, newest first: who called, for which application,
  what, and what the gateway decided and why. The page polls it every 2 s while it is visible.
"""

from __future__ import annotations

from datetime import datetime, timezone

from services.dashboard import data, explain
from services.dashboard.data import portfolio
from services.dashboard.data.workspace import product_label

RUNTIME_LIMIT = 50


def _utc(ts: datetime | None) -> datetime | None:
    return ts if ts is None or ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def agent_row(b: dict) -> dict:
    from sim.fleet import BY_ID

    script = BY_ID.get(b["buyer_id"])
    return {"principal_id": b["buyer_id"], "name": b["name"], "status": b.get("status"), "fleet": bool(b.get("fleet")),
            "interface": script.interface if script else None, "environment": script.environment if script else None,
            "pace_s": script.every_s if script else None, "rate_limit": b.get("rate_limit")}


def customers(db) -> dict:
    buyers = {b["buyer_id"]: b for b in db["buyers"].find({}, {"_id": 0})}
    names = {p["product_id"]: p["name"] for p in db["products"].find({}, {"_id": 0, "product_id": 1, "name": 1})}
    grants = list(db["grants"].find({"status": "active"}, {"_id": 0}))
    tiles = []
    for b in portfolio.ordered([b for b in buyers.values() if b["kind"] == "application" and not b.get("internal") and not b.get("fleet")],
                               "buyer_id", portfolio.APPLICATION_ORDER):
        mine = [g for g in grants if g["application_id"] == b["buyer_id"]]
        agents = sorted((agent_row(x) for x in buyers.values() if x["kind"] == "principal" and x.get("principal_type") == "agent"
                         and x.get("application_id") == b["buyer_id"]), key=lambda a: (a["pace_s"] is None, a["pace_s"] or 0, a["principal_id"]))
        tiles.append({
            "application_id": b["buyer_id"], "application": b["name"],
            "organisation": buyers.get(b.get("organisation_id"), {}).get("name"),
            "channel": b.get("route"), "partner": buyers.get(b.get("partner_id"), {}).get("name"),
            "agents": agents,
            "products_by_environment": {env: sorted(names.get(g["product_id"], g["product_id"]) for g in mine if g["environment"] == env)
                                        for env in portfolio.ENVIRONMENTS},
        })
    return {"applications": tiles}


def runtime(db, limit: int = RUNTIME_LIMIT, now: datetime | None = None) -> dict:
    """The latest `limit` fleet receipts, whatever the application, as one list."""
    receipts = list(db["receipts"].find({"traffic": "fleet"}, {"_id": 0}).sort("ts", -1).limit(limit))
    buyers = {b["buyer_id"]: b["name"] for b in db["buyers"].find({"buyer_id": {"$in": sorted({x for r in receipts for x in
                                                                                             (r.get("principal_id"), r.get("application_id")) if x})}},
                                                                  {"_id": 0, "buyer_id": 1, "name": 1})}
    names = {p["product_id"]: p["name"] for p in db["products"].find({"product_id": {"$in": sorted({r["product_id"] for r in receipts})}},
                                                                     {"_id": 0, "product_id": 1, "name": 1})}
    rows = []
    for r in receipts:
        auth = r.get("authorization") or {}
        rows.append({
            "receipt_id": r["receipt_id"], "ts": data.iso(_utc(r.get("ts"))), "environment": r.get("environment"),
            "agent": buyers.get(r.get("principal_id"), r.get("principal_id")), "principal_id": r.get("principal_id"),
            "application": buyers.get(r.get("application_id"), r.get("application_id")), "application_id": r.get("application_id"),
            "product": product_label(r, names.get(r["product_id"])),
            "decision": auth.get("decision"), "reasons": auth.get("reasons") or [],
            "reason": explain.reasons_text(auth.get("reasons"), r) if auth.get("reasons") else None,
        })
    return {"as_of": data.iso(now or datetime.now(timezone.utc)), "runtime": rows}
