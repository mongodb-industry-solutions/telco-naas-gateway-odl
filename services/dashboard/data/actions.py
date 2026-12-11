"""Alpenmarkt's Sites and Sessions, and the fulfilment card: read-only data for the action path.

Plain dicts, like the rest of the data package. Reads `sites`, `site_orders`, `sessions`, `capacity_budgets` and
`products`; writes nothing (the calls that change them are the answer service's, asked for by product_call.py).

What the application sees and what the network said are kept apart here as on the wire: a site's order shows its declared
state and, when it is not feasible, the application's own target names (`unmetTargets`); the layer's reasons name its
inventory and live on the receipt, in the trace. A number is never shown (a till is its own reference), and never a
hash.
"""

from __future__ import annotations

from datetime import datetime, timezone

from services.dashboard import data

ACTION_PRODUCTS = ("site-connectivity", "quality-on-demand", "qos-profiles")
SESSION_LIMIT = 20
END_LABELS = {"DELETE_REQUESTED": "ended by the buyer", "DURATION_EXPIRED": "the duration passed", "NETWORK_TERMINATED": "ended by the layer"}
OUTCOME_LABELS = {"ENDED": "ended by the buyer", "EXPIRED": "the duration passed", "SITE_ENDED": "its store was closed"}  # the end receipt's own word


def _utc(ts):
    return ts if ts is None or ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def _order_row(o: dict) -> dict:
    from services.answer.adapters import fulfilment as layer
    from services.answer.site_orders import wire_targets

    held = o.get("fulfilment") or {}
    return {
        "site_order_id": o["site_order_id"], "state": o["state"], "targets": wire_targets(o.get("targets") or {}),
        "unmet": layer.unmet_targets(held.get("reasons") or []) if o["state"] == "NOT_FEASIBLE" else [],
        "created_at": data.iso(_utc(o.get("created_at"))), "activated_at": data.iso(_utc(o.get("activated_at"))),
        "cancelled_at": data.iso(_utc(o.get("cancelled_at"))), "layer": held.get("layer"),
        "receipt_id": (o.get("receipt_ids") or [None])[-1],
    }


def _session_row(s: dict, outcomes: dict) -> dict:
    last = (s.get("receipt_ids") or [None])[-1]
    return {
        "session_id": s["session_id"], "site_ref": s.get("site_ref"), "till": s.get("terminal_ref"),
        "profile": s.get("profile"), "state": s["state"],
        "end": OUTCOME_LABELS.get(outcomes.get(last)) or END_LABELS.get(s.get("end_reason")),
        "end_reason": s.get("end_reason"), "duration_s": s.get("duration_granted_s") or s.get("duration_requested_s"),
        "started_at": data.iso(_utc(s.get("started_at"))), "expires_at": data.iso(_utc(s.get("expires_at"))),
        "ended_at": data.iso(_utc(s.get("ended_at"))), "site_order_id": s.get("site_order_id"),
        "layer": (s.get("fulfilment") or {}).get("layer"), "receipt_id": last,
    }


def actions(db, application_id: str, env: str, layer_status: dict | None = None) -> dict | None:
    """The application's sites, their orders in `env`, its sessions and the budgets above the layer: None for an
    application that has no registered sites (no action products to show)."""
    app = db["buyers"].find_one({"buyer_id": application_id, "kind": "application"}, {"_id": 0, "organisation_id": 1})
    sites = list(db["sites"].find({"organisation_id": (app or {}).get("organisation_id")}, {"_id": 0})) if app else []
    if not sites:
        return None
    orders = list(db["site_orders"].find({"application_id": application_id, "environment": env}, {"_id": 0}).sort("created_at", -1))
    sessions = list(db["sessions"].find({"application_id": application_id, "environment": env}, {"_id": 0}).sort("created_at", -1).limit(SESSION_LIMIT))
    live = {}
    for s in db["sessions"].find({"application_id": application_id, "environment": env, "state": "ACTIVE"}, {"_id": 0}):
        live.setdefault(s.get("site_ref"), []).append(s)
    rows = []
    for site in sorted(sites, key=lambda x: x["site_ref"]):
        latest = next((o for o in orders if o["site_ref"] == site["site_ref"]), None)
        active_sessions = live.get(site["site_ref"], [])
        busy = {s.get("terminal_ref"): s for s in active_sessions}
        rows.append({
            "site_ref": site["site_ref"], "name": site["name"], "area": site["area"], "status": site["status"],
            "order": _order_row(latest) if latest else None,
            "tills": [{"device_ref": d["device_ref"], "boosted": d["device_ref"] in busy,
                       "profile": (busy.get(d["device_ref"]) or {}).get("profile")} for d in site.get("devices", [])],
            "sessions_active": len(active_sessions),
        })
    ended = [(s.get("receipt_ids") or [None])[-1] for s in sessions if s["state"] == "ENDED"]
    outcomes = {r["receipt_id"]: (r.get("action") or {}).get("outcome")
                for r in db["receipts"].find({"receipt_id": {"$in": [x for x in ended if x]}}, {"_id": 0, "receipt_id": 1, "action": 1})}
    products = {p["product_id"]: p for p in db["products"].find({"product_id": {"$in": list(ACTION_PRODUCTS)}}, {"_id": 0})}
    budgets = [{"budget_id": b["budget_id"], "product": products.get(b["product_id"], {}).get("name", b["product_id"]), "area": b.get("area"),
                "unit": b["unit"], "profile": b.get("profile"), "budget": b["budget"], "committed": b["committed"]}
               for b in db["capacity_budgets"].find({"product_id": {"$in": list(ACTION_PRODUCTS)}}, {"_id": 0}).sort("budget_id", 1)]
    seen = next((x["fulfilment"]["layer"] for x in (*orders, *sessions) if (x.get("fulfilment") or {}).get("layer")), None)
    return {
        "sites": rows, "sessions": [_session_row(s, outcomes) for s in sessions], "budgets": budgets,
        "tills": [{"device_ref": d["device_ref"], "site_ref": s["site_ref"], "site": s["name"]} for s in sorted(sites, key=lambda x: x["site_ref"])
                  for d in s.get("devices", [])],
        "fulfilment": {"layer": seen or "simulated", "products": [{"product_id": p["product_id"], "name": p["name"], "status": p["status"]}
                                                                  for k in ACTION_PRODUCTS if (p := products.get(k))],
                       "layer_status": layer_status},
    }
