"""Portfolio & customers (`/`): read-only data for the shell's home page.

Plain dicts, like data.py, served through /api/portfolio to the Next.js front end. Reads `products`,
`source_dependencies`, `buyers`, `grants`, `ingest_dlq` and `deliveries`, and the stream processing workspace
through data.workspace_processors(). Writes nothing.
"""

from __future__ import annotations

from datetime import datetime, timezone

from services.dashboard import data
from sim.identity import NARRATIVE_SUBSCRIBER, msisdn, msisdn_hash

ENVIRONMENTS = ("production", "preproduction", "sandbox")
LIFECYCLE = ("draft", "validated", "sandbox", "certified", "live", "retired")

# What moves each seeded product to its next status. A build note: the console shows it only with Build notes on.
NEXT_STEP = {
    "consent-info": "draft until its CAMARA definition is imported",
    "site-connectivity": "fulfilled by the IBN network-automation platform through the fulfilment interface; promotion follows a review",
    "quality-on-demand": "fulfilled by the IBN network-automation platform through the fulfilment interface",
    "qos-profiles": "the layer's own profiles; promoted with Quality on Demand",
}

# How a product is fulfilled where that is simulated: a Build note the portfolio renders with `keep` (what
# is simulated is stated in the Build notes and the narrative, never as a label on the demo's face).
BUILD_NOTE = {"site-connectivity": "fulfilment: simulated layer · IBN lifecycle",
              "quality-on-demand": "fulfilment: simulated layer · IBN lifecycle",
              "qos-profiles": "fulfilment: simulated · the layer's own profiles",
              "fiber-availability": "fulfilment: an external fiber-availability source · simulated occupancy · proximity only"}

# Narrative order; anything else follows, alphabetically.
PRODUCT_ORDER = ("sim-swap-standard", "sim-swap-premium", "sim-swap-subscriptions", "sim-swap-subscriptions-premium",
                 "device-swap-standard", "device-swap-premium", "consent-info", "fiber-availability", "site-connectivity",
                 "quality-on-demand", "qos-profiles")
APPLICATION_ORDER = ("app-northstar-fraud", "app-northstar-payments", "app-meridian-fraud", "app-cedar-fraud", "app-alpenmarkt-stores",
                     "app-retail-instore")


def provenance(product: dict) -> str:
    """Where a product came from, said on its card and in the Studio: seeded, or composed in the Studio on a
    date, and whether it is kept in the baseline. So a reviewer can tell what was built live from what was there."""
    origin = product.get("origin") or {}
    if origin.get("kind") != "studio":
        return "Seeded"
    when = origin.get("composed_at")
    text = "Composed in the Studio" + (f" on {when.day} {when:%b}" if isinstance(when, datetime) else "")
    return text + (" · kept in the baseline" if origin.get("kept_at") else " · not kept")


def ordered(docs: list[dict], key: str, order: tuple) -> list[dict]:
    rank = {v: i for i, v in enumerate(order)}
    return sorted(docs, key=lambda d: (rank.get(d[key], len(order)), d[key]))


# The story in a line (the proof chain). Each step links to where it
# happens; step 02 opens Ana's subscriber view.
STORY = [
    {"n": "01", "title": "Source changes", "caption": "systems of record",
     "href": "/app/app-northstar-fraud?env=sandbox#run-single-event", "tip": "story_source"},
    {"n": "02", "title": "Fact record", "caption": "source time, measured freshness",
     "href": f"/subscriber/{msisdn_hash(msisdn(NARRATIVE_SUBSCRIBER))}#facts", "tip": "fact_record"},
    {"n": "03", "title": "Product contract", "caption": "CAMARA, versioned",
     "href": "/studio?product=sim-swap-premium#contract", "tip": "contract_mode"},
    {"n": "04", "title": "Policy + meter", "caption": "grant, legal basis, quota",
     "href": "/app/app-northstar-fraud?env=production&product=sim-swap-premium#policy", "tip": "policy_context"},
    {"n": "05", "title": "Receipt", "caption": "the decision trace",
     "href": "/app/app-northstar-fraud?env=production#runtime", "tip": "trace_dimensions"},
]

PURPOSES = {"dpv:FraudPreventionAndDetection": "Fraud prevention and detection", "dpv:ServiceProvision": "Service provision"}


def _utc(ts: datetime) -> datetime:
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def watermark(dep: dict, workspace: dict, now: datetime) -> dict:
    """Completeness watermark for one source dependency, derived from its own processor (never a median).

    A running processor with Kafka offset lag 0 is complete through now: a quiet source is current. Behind
    or stopped, the dependency is complete only through its last checkpoint, and the age grows from there.
    """
    objective = dep.get("objective_watermark_age_ms")
    out = {"objective_ms": objective, "age_ms": None, "complete_through": None, "state": None, "note": None}
    if dep.get("mechanism") == "REQUEST-TIME-API":  # no copy to be behind; each answer carries its own as-of
        return {**out, "state": "request_time", "note": "asked at the answer: readiness is each response's own version and as-of"}
    if workspace.get("error"):
        return {**out, "state": "unknown", "note": f"workspace unreachable: {workspace['error']}"}
    proc = workspace["processors"].get(dep["processor"])
    if not proc:
        return {**out, "state": "not_deployed", "note": f"processor {dep['processor']} not deployed"}
    checkpoint = proc.get("last_checkpoint")
    if proc.get("state") == "STARTED" and proc.get("kafkaTotalOffsetLag") == 0:
        return {**out, "state": "current", "age_ms": 0, "complete_through": data.iso(now), "note": "offset lag 0: complete through now"}
    if not checkpoint:
        return {**out, "state": "behind" if proc.get("state") == "STARTED" else "stopped", "note": "no checkpoint yet"}
    age = round((now - _utc(datetime.fromisoformat(checkpoint.replace("Z", "+00:00")))).total_seconds() * 1000)
    state = "behind" if proc.get("state") == "STARTED" else "stopped"
    note = (f"offset lag {proc.get('kafkaTotalOffsetLag')}" if state == "behind" else f"processor {proc.get('state', '').lower()}") + "; complete through its last checkpoint"
    return {**out, "state": state, "age_ms": age, "complete_through": checkpoint, "note": note}


def within_objective(wm: dict) -> bool | None:
    if wm["age_ms"] is None or wm["objective_ms"] is None:
        return None
    return wm["age_ms"] <= wm["objective_ms"]


def last_answer(db, dependency_id: str) -> dict | None:
    """A request-time source's latest call, from the latest receipt that read it: when, how it went, its generation."""
    r = next(iter(db["receipts"].find({"transport.source.dependency_id": dependency_id},
                                      {"_id": 0, "ts": 1, "transport.source": 1, "readiness": 1}).sort("ts", -1).limit(1)), None)
    if r is None:
        return None
    src, ready = (r.get("transport") or {}).get("source") or {}, r.get("readiness") or {}
    as_of = next(iter((ready.get("as_of") or {}).values()), None)
    return {"at": data.iso(_utc(r["ts"])), "state": src.get("state"), "latency_ms": src.get("latency_ms"),
            "generation": ready.get("inventory_version"), "as_of": data.iso(_utc(as_of)) if as_of else None,
            "readiness": ready.get("state")}


def portfolio(db, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    workspace = data.workspace_processors()
    deps = {d["dependency_id"]: d for d in db["source_dependencies"].find({}, {"_id": 0}).sort("dependency_id", 1)}
    dep_rows = []
    for d in deps.values():
        wm = watermark(d, workspace, now)
        row = {**d, "watermark": wm, "within_objective": within_objective(wm)}
        if wm["state"] == "request_time":  # what the source said last, read from the latest receipt
            row["last_answer"] = last_answer(db, d["dependency_id"])
        dep_rows.append(row)
    dep_by_id = {d["dependency_id"]: d for d in dep_rows}

    products = ordered(list(db["products"].find({}, {"_id": 0})), "product_id", PRODUCT_ORDER)
    buyers = {b["buyer_id"]: b for b in db["buyers"].find({}, {"_id": 0})}
    grants = list(db["grants"].find({"status": "active"}, {"_id": 0}))
    names = {p["product_id"]: p["name"] for p in products}

    product_rows = [{
        **p,
        "purpose_label": PURPOSES.get(p["purpose"], p["purpose"]),
        "next_step": NEXT_STEP.get(p["product_id"]),
        "provenance": provenance(p),
        "build_note": BUILD_NOTE.get(p["product_id"]),
        "lifecycle_index": LIFECYCLE.index(p["status"]) if p["status"] in LIFECYCLE else None,
        # The market's two labels: Live, or Sandbox beta (sandbox and certified: callable, not yet sold)
        "market": {"live": "live", "sandbox": "sandbox_beta", "certified": "sandbox_beta"}.get(p["status"]),
        "dependencies": [{"dependency_id": i, "name": dep_by_id.get(i, {}).get("name", i),
                          "state": dep_by_id.get(i, {}).get("watermark", {}).get("state"),
                          "within_objective": dep_by_id.get(i, {}).get("within_objective")} for i in p.get("source_dependencies", [])],
        "grants_active": sum(1 for g in grants if g["product_id"] == p["product_id"]),
    } for p in products]

    applications = []
    # the agent fleet's applications are on /agents, not among the story's customers
    for b in ordered([b for b in buyers.values() if b["kind"] == "application" and not b.get("internal") and not b.get("fleet")],
                     "buyer_id", APPLICATION_ORDER):
        mine = [g for g in grants if g["application_id"] == b["buyer_id"]]
        applications.append({
            **b,
            "organisation": buyers.get(b.get("organisation_id"), {}).get("name"),
            "partner": buyers.get(b.get("partner_id"), {}).get("name"),
            "principals": sorted(x["buyer_id"] for x in buyers.values() if x["kind"] == "principal" and not x.get("fleet") and x.get("application_id") == b["buyer_id"]),  # the fleet's agents are listed as agents
            "products_by_environment": {env: sorted(names.get(g["product_id"], g["product_id"]) for g in mine if g["environment"] == env)
                                        for env in ENVIRONMENTS},
            "test_only": sum(1 for g in mine if g.get("test_only")),
        })

    # "Needs attention" is the exception read model (data/exceptions.py), not computed here.
    by_status = {}
    for p in products:
        by_status[p["status"]] = by_status.get(p["status"], 0) + 1
    apps_direct = sum(1 for a in applications if a.get("route") == "direct")
    ingested = [d for d in dep_rows if d["watermark"]["state"] != "request_time"]  # no copy to be fresh or stale
    return {
        "now": data.iso(now),
        "kpis": {
            "products": len(products), "products_by_status": by_status,
            "applications": len(applications), "applications_direct": apps_direct, "applications_via_partner": len(applications) - apps_direct,
            "grants_by_environment": {env: sum(1 for g in grants if g["environment"] == env) for env in ENVIRONMENTS},
            # Only connected sources count toward "current": not connected is an absence, never a breach.
            # The ingest KPIs count the sources the gateway keeps a copy of: a request-time source is asked
            # at the answer, and each answer's receipt carries its own as-of.
            "dependencies": len(dep_rows), "dependencies_current": sum(1 for d in ingested if d["watermark"]["state"] == "current"),
            "dependencies_connected": sum(1 for d in ingested if d["watermark"]["state"] not in ("not_deployed", "unknown")),
            # "Sources within freshness objective": connected sources whose data age is within their objective.
            "dependencies_within_objective": sum(1 for d in ingested if d["watermark"]["state"] not in ("not_deployed", "unknown")
                                                 and d["within_objective"]),
            "dependencies_not_connected": sum(1 for d in ingested if d["watermark"]["state"] == "not_deployed"),
            "dependencies_request_time": len(dep_rows) - len(ingested),
        },
        "products": product_rows,
        "applications": applications,
        "dependencies": dep_rows,
        "workspace_error": workspace.get("error"),
        "story": STORY,
    }
