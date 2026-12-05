"""Exceptions: the read model behind "Needs attention" and /operations.

An exception is a derived document, not a collection:
  {kind: operational | workflow, type, title, state, objective, affected: {products[], dependency, application},
   owner: {system, link}, next_action: {label, route}, since, count, note?}
`note` is a build note (what moves a workflow item on), shown only with Build notes on.

One exception per root cause: a stopped processor is one problem with one owner, so it yields
`processor_stopped` carrying the watermark age as its consequence, never a second `watermark_breach` for the
same dependency. The same rule groups the dead-letter deliveries under the callback outage that caused them: one
`delivery_dead_letter` per callback, one `delivery_retrying` per failing callback, and one `freshness_hold` for every
delivery waiting on the consent feed (from `deliveries`; none while nothing is failing or held).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from services.dashboard import data
from services.dashboard.fmt import age
from services.dashboard.data.portfolio import NEXT_STEP, PRODUCT_ORDER, ordered, watermark

OPLOG_WINDOW_MIN_H = 24
GRANT_EXPIRY_WARNING = timedelta(days=14)
DLQ_TITLES = {
    "envelope": "Events rejected: envelope not understood",
    "known_subscriber": "Events rejected: unknown subscriber",
    "projection": "Events rejected: no fact kept for this event type",
}


def _age(ms: int | None) -> str:
    return age(ms)


def _products_on(dependency_id: str, products: list[dict]) -> list[str]:
    return [p["name"] for p in products if dependency_id in p.get("source_dependencies", [])]


def _deliveries(deliveries: list[dict], products: list[dict], now: datetime) -> list[dict]:
    """One exception per root cause: per failing callback (retrying), per callback outage (dead letters), and one for
    the governance hold."""
    names = {p["product_id"]: p["name"] for p in products}
    out = []

    def by_callback(state_test):
        """By the callback's host: an outage is the partner's endpoint, whichever of its paths was called."""
        groups: dict[str, list[dict]] = {}
        for d in deliveries:
            if state_test(d["state"]):
                url = (d.get("callback") or {}).get("url", "unknown")
                groups.setdefault(urlsplit(url).netloc or url, []).append(d)
        return groups

    def since(ds, field="created_at"):
        times = [d.get(field) for d in ds if d.get(field)]
        return data.iso(min(times)) if times else None

    def affected(ds):
        return {"products": sorted({names.get(d["product_id"], d["product_id"]) for d in ds}), "dependency": None,
                "application": ", ".join(sorted({d["application_id"] for d in ds}))}

    for host, ds in by_callback(lambda s: s == "FAILED_RETRYABLE" or s.startswith("RETRY_")).items():
        out.append({"kind": "operational", "type": "delivery_retrying", "title": f"Callback failing: {host}",
                    "state": f"{len(ds)} deliver{'y' if len(ds) == 1 else 'ies'} retrying", "objective": "acknowledged on retry",
                    "affected": affected(ds), "owner": {"system": "Partner callback · emission service", "link": "/operations#delivery-health"},
                    "next_action": {"label": "Watch the retries; the partner restores its callback", "route": "/operations#delivery-health"},
                    "since": since(ds), "count": len(ds)})
    for host, ds in by_callback(lambda s: s == "DEAD_LETTER").items():
        out.append({"kind": "operational", "type": "delivery_dead_letter", "title": f"Callback outage: {host}",
                    "state": f"{len(ds)} deliver{'y' if len(ds) == 1 else 'ies'} in the dead letter", "objective": "0",
                    "affected": affected(ds), "owner": {"system": "Partner callback · emission service", "link": "/operations#delivery-health"},
                    "next_action": {"label": "Contact the partner; each delivery keeps its event and receipt", "route": "/operations#delivery-health"},
                    "since": since(ds, "updated_at"), "count": len(ds)})
    held = [d for d in deliveries if d["state"] == "HELD_FRESHNESS"]
    if held:
        over = sum(1 for d in held if d.get("hold_exceeded_at"))
        out.append({"kind": "operational", "type": "freshness_hold", "title": "Deliveries held: the consent feed is behind",
                    "state": f"{len(held)} held" + (f" · {over} past the 5-minute bound" if over else ""),
                    "objective": "released when the consent feed is current", "affected": affected(held),
                    "owner": {"system": "Consent platform → processor consent-changes", "link": "/ops"},
                    "next_action": {"label": "Resume the consent feed; held deliveries are re-evaluated, never sent unauthorized", "route": "/ops"},
                    "since": since(held, "held_since"), "count": len(held)})
    return out


def derive(*, products: list[dict], dependencies: list[dict], grants: list[dict], workspace: dict,
           dlq_groups: list[dict], oplog_window_h: float | None, now: datetime, deliveries: list[dict] = ()) -> list[dict]:
    """Pure: every exception from plain inputs. dlq_groups: [{check, topic, n, latest}]; deliveries: retrying, held and
    recent dead-letter deliveries (data/deliveries.for_exceptions)."""
    products = ordered(products, "product_id", PRODUCT_ORDER)
    by_topic = {d["topic"]: d for d in dependencies}
    out: list[dict] = []

    for dep in dependencies:
        wm = watermark(dep, workspace, now)
        objective = dep.get("objective_watermark_age_ms")
        affected = {"products": _products_on(dep["dependency_id"], products), "dependency": dep["name"], "application": None}
        owner = {"system": f"{dep['owner_system']} → processor {dep['processor']}", "link": "/ops"}
        if wm["state"] == "stopped":
            out.append({
                "kind": "operational", "type": "processor_stopped",
                "title": f"{dep['name']}: ingest paused",
                "state": f"processor stopped · watermark {_age(wm['age_ms'])}", "objective": f"≤ {_age(objective)}",
                "affected": affected, "owner": owner,
                "next_action": {"label": "An operator resumes ingest", "route": "/ops"},
                "since": wm["complete_through"], "count": 1,
            })
        elif wm["state"] == "behind" and wm["age_ms"] is not None and objective is not None and wm["age_ms"] > objective:
            out.append({
                "kind": "operational", "type": "watermark_breach",
                "title": f"{dep['name']}: data older than its objective",
                "state": f"watermark {_age(wm['age_ms'])}", "objective": f"≤ {_age(objective)}",
                "affected": affected, "owner": owner,
                "next_action": {"label": "Check the processor's offset lag in diagnostics", "route": "/ops"},
                "since": wm["complete_through"], "count": 1,
            })

    for g in dlq_groups:
        dep = by_topic.get(g.get("topic"))
        out.append({
            "kind": "operational", "type": "ingest_dlq",
            "title": DLQ_TITLES.get(g["check"], f"Events rejected: {g['check']}"),
            "state": f"{g['n']} event{'s' if g['n'] != 1 else ''} held back", "objective": "0",
            "affected": {"products": _products_on(dep["dependency_id"], products) if dep else [],
                         "dependency": dep["name"] if dep else g.get("topic"), "application": None},
            "owner": {"system": f"Ingest · {dep['processor'] if dep else 'processor'} dead-letter queue", "link": "/ops"},
            "next_action": {"label": "Inspect the rejected events", "route": "/ops"},
            "since": g.get("latest"), "count": g["n"],
        })

    out += _deliveries(list(deliveries), products, now)

    if oplog_window_h is not None and oplog_window_h < OPLOG_WINDOW_MIN_H:
        out.append({
            "kind": "operational", "type": "oplog_window_low",
            "title": "Change-stream history shorter than a day",
            "state": f"oplog window {oplog_window_h:.1f} h", "objective": f"≥ {OPLOG_WINDOW_MIN_H} h",
            "affected": {"products": [], "dependency": None, "application": None},
            "owner": {"system": "MongoDB cluster", "link": "/ops"},
            "next_action": {"label": "Size the oplog for consumer downtime", "route": "/ops"},
            "since": None, "count": 1,
        })

    for p in products:
        pid, link = p["product_id"], f"/studio?product={p['product_id']}"
        owner = {"system": "Product studio", "link": link}
        base = {"kind": "workflow", "affected": {"products": [p["name"]], "dependency": None, "application": None},
                "owner": owner, "since": None, "count": 1}
        if p.get("kind") == "action":  # a live action product: the fulfilment layer decides, the gateway receipts
            out.append({**base, "type": "fulfilment_integration", "title": f"{p['name']}: fulfilment layer",
                        "state": f"{p['status']} · fulfilment layer: IBN network automation", "objective": "fulfilled through the fulfilment interface",
                        "next_action": {"label": "Open in the Studio", "route": link},
                        "note": "the gateway calls the IBN network-automation platform through the fulfilment interface; admission stays deterministic on its side"})
        elif p.get("api_version") == "pending-import":
            out.append({**base, "type": "contract_pin_pending", "title": f"{p['name']}: contract not yet imported",
                        "state": f"{p['status']} · pin pending", "objective": "CAMARA definition imported and pinned",
                        "next_action": {"label": "Import the CAMARA definition", "route": link}})
        elif p["status"] in ("validated", "sandbox", "certified"):
            out.append({**base, "type": "awaiting_promotion", "title": f"{p['name']}: awaiting promotion",
                        "state": p["status"], "objective": "live",
                        "next_action": {"label": "Promote in the Studio", "route": link}, "note": NEXT_STEP.get(pid)})

    names = {p["product_id"]: p["name"] for p in products}
    for g in grants:
        valid_to = g.get("valid_to")
        if g.get("status") == "active" and valid_to and valid_to - now <= GRANT_EXPIRY_WARNING:
            out.append({"kind": "workflow", "type": "grant_expiring", "title": f"Grant expiring: {names.get(g['product_id'], g['product_id'])}",
                        "state": f"expires {data.iso(valid_to)}", "objective": "renewed before expiry",
                        "affected": {"products": [names.get(g["product_id"], g["product_id"])], "dependency": None, "application": g["application_id"]},
                        "owner": {"system": "Relationship desk", "link": "/"}, "next_action": {"label": "Renew the grant", "route": "/"},
                        "since": None, "count": 1})
    return out


def dlq_groups(db) -> list[dict]:
    pipeline = [
        {"$group": {"_id": {"check": {"$ifNull": ["$doc._check", "unlabelled"]}, "topic": "$_stream_meta.source.topic"},
                    "n": {"$sum": 1}, "latest": {"$max": "$dlqTime"}}},
        {"$sort": {"_id.check": 1}},
    ]
    return [{"check": r["_id"]["check"], "topic": r["_id"].get("topic"), "n": r["n"], "latest": data.iso(r.get("latest"))}
            for r in db[data.ops.DLQ_COLL].aggregate(pipeline)]


def exceptions(db, now: datetime | None = None, with_oplog: bool = True) -> list[dict]:
    from services.dashboard.data import deliveries
    from sim.estate import COLLECTION, retention

    now = now or datetime.now(timezone.utc)
    oplog_h = None
    if with_oplog:
        try:
            oplog_h = retention(db.client)["oplog_window_h"]
        except Exception:  # local/oplog stats unavailable: the check is skipped, not invented
            oplog_h = None
    return derive(
        products=list(db["products"].find({}, {"_id": 0})),
        dependencies=list(db["source_dependencies"].find({}, {"_id": 0})),
        grants=list(db["grants"].find({}, {"_id": 0})),
        workspace=data.workspace_processors(),
        dlq_groups=dlq_groups(db),
        oplog_window_h=oplog_h,
        now=now,
        deliveries=deliveries.for_exceptions(db, now),
    )


def operational_count(items: list[dict]) -> int:
    return sum(1 for e in items if e["kind"] == "operational")
