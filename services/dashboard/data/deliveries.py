"""Deliveries on screen: read-only views of what the emission service did (services/emission).

- `fan_out`: the last event delivered to an application in an environment, and what every subscription on that line
  got: one row per delivery (application, route, product and tier, state, attempts, hold, receipt), plus the story's
  applications with no subscription on the line (Meridian: not entitled, nothing sent).
- `subscriptions`: an application's push subscriptions in an environment.
- `health`: Operations' delivery health over the last day, by outcome, with the emission service's line (its
  heartbeat in stream_offsets) and the latest deliveries.
- `delivery_detail`: the trace panel's transport story for a delivery receipt (attempts, states, hold), and the gateway's
  time on it (`gateway_ms`).
- `for_events`: the delivery that source events caused for one application's product, and its receipt once it has one:
  what Run single event looks for after it publishes a source event.

find and aggregate only, like the rest of the console.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from services.dashboard import data
from services.dashboard.data.portfolio import APPLICATION_ORDER, ordered

EMISSION = "emission"
ALIVE_S = 10  # the emission service's sweeper writes alive_at every second
WINDOW = timedelta(hours=24)
RETRYING = ("FAILED_RETRYABLE", "RETRY_1", "RETRY_2", "RETRY_3", "DISPATCHED")
BUCKETS = {"ACKNOWLEDGED": "acknowledged", "SUPPRESSED_AUTHORIZATION": "suppressed", "HELD_FRESHNESS": "held",
           "DEAD_LETTER": "dead_letter", **{s: "retrying" for s in RETRYING}, "EVALUATING": "retrying", "EXHAUSTED": "dead_letter"}
LATEST = 8


def _utc(ts):
    return None if ts is None else (ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc))


def held_ms(d: dict, now: datetime) -> int | None:
    since = _utc(d.get("held_since"))
    if not since:
        return None
    until = _utc(d.get("evaluated_at")) if d.get("state") != "HELD_FRESHNESS" else now
    return max(0, round(((until or now) - since).total_seconds() * 1000))


def row(d: dict, buyers: dict, products: dict, now: datetime) -> dict:
    app = buyers.get(d["application_id"], {})
    product = products.get(d["product_id"], {})
    return {
        "delivery_id": d["delivery_id"], "application_id": d["application_id"], "application": app.get("name", d["application_id"]),
        "route": app.get("route"), "partner": buyers.get(d.get("partner_id"), {}).get("name"),
        "product": product.get("name", d["product_id"]), "tier": product.get("tier"), "state": d["state"],
        "attempts": [a.get("http_status") for a in d.get("attempts", [])], "held_ms": held_ms(d, now),
        "hold_exceeded": bool(d.get("hold_exceeded_at")), "late": bool(d.get("late")),
        "receipt_id": d.get("receipt_id"), "created_at": data.iso(_utc(d.get("created_at"))),
        "callback": (d.get("callback") or {}).get("url"), "data": (d.get("event") or {}).get("data"),
    }


def _refs(db) -> tuple[dict, dict]:
    buyers = {b["buyer_id"]: b for b in db["buyers"].find({}, {"_id": 0})}
    products = {p["product_id"]: p for p in db["products"].find({"delivery": "push"}, {"_id": 0})}
    return buyers, products


def fan_out(db, application_id: str, environment: str, now: datetime | None = None) -> dict | None:
    """The last event delivered to this application here, and every delivery it caused. None: nothing yet."""
    now = now or datetime.now(timezone.utc)
    last = list(db["deliveries"].find({"application_id": application_id, "environment": environment}, {"_id": 0})
                .sort("created_at", -1).limit(1))
    if not last:
        return None
    event = last[0]
    buyers, products = _refs(db)
    rows = [row(d, buyers, products, now) for d in db["deliveries"].find({"source_event_id": event["source_event_id"]}, {"_id": 0})]
    rows = ordered(rows, "application_id", APPLICATION_ORDER)
    on_line = {s["application_id"] for s in db["subscriptions"].find(
        {"subscriber_id": event["subscriber_id"], "environment": environment, "status": "active"}, {"application_id": 1})}
    delivered = {r["application_id"] for r in rows}
    # the SIM Swap story's applications: not Alpenmarkt (site connectivity, QoD) nor the retail channel (fiber availability)
    story = [a for a in APPLICATION_ORDER if buyers.get(a, {}).get("kind") == "application"
             and a not in ("app-alpenmarkt-stores", "app-retail-instore")]
    return {
        "source_event_id": event["source_event_id"], "subscriber_id": event["subscriber_id"], "family": event.get("family"),
        "event_time": data.iso(_utc(event.get("event_time"))), "late": bool(event.get("late")), "environment": environment,
        "deliveries": rows,
        "not_subscribed": [buyers[a]["name"] for a in story if a not in delivered and a not in on_line],
    }


def subscriptions(db, application_id: str, environment: str) -> list[dict]:
    buyers, products = _refs(db)
    out = []
    for s in db["subscriptions"].find({"application_id": application_id, "environment": environment}, {"_id": 0}).sort("subscription_id", 1):
        out.append({"subscription_id": s["subscription_id"], "subscriber_id": s["subscriber_id"],
                    "product": products.get(s["product_id"], {}).get("name", s["product_id"]), "product_id": s["product_id"],
                    "status": s["status"], "events_sent": s.get("events_sent", 0), "max_events": s.get("max_events"),
                    "created_via": s.get("created_via"), "callback": s["callback"]["url"], "owner": s["callback"]["owner"],
                    "ended": (s.get("ended") or {}).get("reason")})
    return out


def emission_status(db, now: datetime) -> dict:
    doc = db["stream_offsets"].find_one({"_id": EMISSION}, {"alive_at": 1, "updated_at": 1}) or {}
    alive = _utc(doc.get("alive_at"))
    running = bool(alive and (now - alive).total_seconds() <= ALIVE_S)
    return {"running": running, "alive_at": data.iso(alive), "last_change_at": data.iso(_utc(doc.get("updated_at")))}


def health(db, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    counts = {"acknowledged": 0, "retrying": 0, "held": 0, "suppressed": 0, "dead_letter": 0}
    for d in db["deliveries"].find({"created_at": {"$gte": now - WINDOW}}, {"state": 1}):
        counts[BUCKETS.get(d["state"], "retrying")] += 1
    buyers, products = _refs(db)
    latest = [row(d, buyers, products, now) for d in db["deliveries"].find({}, {"_id": 0}).sort("created_at", -1).limit(LATEST)]
    return {"window_h": int(WINDOW.total_seconds() // 3600), "counts": counts, "total": sum(counts.values()),
            "emission": emission_status(db, now), "latest": latest}


def delivery_detail(db, delivery_id: str, now: datetime | None = None) -> dict | None:
    now = now or datetime.now(timezone.utc)
    d = db["deliveries"].find_one({"delivery_id": delivery_id}, {"_id": 0})
    if not d:
        return None
    return {"callback": (d.get("callback") or {}).get("url"), "owner": (d.get("callback") or {}).get("owner"),
            "attempts": [{"n": a["n"], "at": data.iso(_utc(a.get("at"))), "http_status": a.get("http_status"), "outcome": a.get("outcome")}
                         for a in d.get("attempts", [])],
            "history": [{"state": h["state"], "at": data.iso(_utc(h.get("at")))} for h in d.get("history", [])],
            "held_ms": held_ms(d, now), "late": bool(d.get("late")), "event_time": data.iso(_utc(d.get("event_time"))),
            "gateway_ms": gateway_ms(d)}


def gateway_ms(d: dict) -> int | None:
    """The gateway's time on one delivery: from the change reaching it (the delivery's creation) to the callback's
    acknowledgement, both stamped by the emission service as they happened. None until the callback has acknowledged: a
    held, retrying or dead-lettered delivery has no round trip yet, and none is made up."""
    start = _utc(d.get("created_at"))
    acked = [_utc(h.get("at")) for h in d.get("history", []) if h.get("state") == "ACKNOWLEDGED" and h.get("at")]
    return max(0, round((acked[-1] - start).total_seconds() * 1000)) if start and acked else None


def for_events(db, application_id: str, environment: str, product_id: str, event_ids: list[str]) -> dict:
    """{"found": bool, "delivery_id", "state", "receipt_id"} for the newest delivery these source events caused for this
    application's product in this environment. `found` is false until the emission service has made one (a source event
    takes a moment to land and fan out, and none is made for a product the application has no active subscription to);
    `receipt_id` is None until the delivery is decided and receipted."""
    d = db["deliveries"].find_one({"application_id": application_id, "environment": environment, "product_id": product_id,
                                   "source_event_id": {"$in": list(event_ids)}},
                                  {"_id": 0, "delivery_id": 1, "state": 1, "receipt_id": 1}, sort=[("created_at", -1)])
    if not d:
        return {"found": False}
    return {"found": True, "delivery_id": d["delivery_id"], "state": d["state"], "receipt_id": d.get("receipt_id")}


def for_exceptions(db, now: datetime) -> list[dict]:
    """The deliveries the exception model reads: retrying and held now, dead letters in the last day."""
    return list(db["deliveries"].find({"$or": [{"state": {"$in": list(RETRYING[:-1]) + ["HELD_FRESHNESS"]}},
                                               {"state": "DEAD_LETTER", "updated_at": {"$gte": now - WINDOW}}]},
                                      {"_id": 0, "delivery_id": 1, "state": 1, "callback": 1, "application_id": 1, "product_id": 1,
                                       "held_since": 1, "hold_exceeded_at": 1, "updated_at": 1, "created_at": 1}))
