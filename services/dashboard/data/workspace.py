"""Application workspace (`/app/{application_id}`): read-only data for one application.

Plain dicts, like the rest of the data package. Reads `buyers`, `grants`, `products`, `source_dependencies`
(through portfolio), `subscriptions` and `receipts`. Writes nothing. Scenario *definitions* live here as data;
running them is services/dashboard/scenarios.py, the console's only publishing path.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from services.answer.adapters import adapter_for, generated_contract
from services.answer.contract import api_root, max_age as max_age_bounds, operations  # read-only: the contracts
from services.answer.readiness import behaviour as freshness_behaviour  # one rule, read-only
from services.dashboard import data, explain
from services.dashboard.data import actions as action_data, deliveries, portfolio, sample as sample_data, studio
from services.governance.entitlement import IMPLICIT_QUOTA, STUDIO_APP
from sim.fiber_locations import SCRIPT as FIBER_SCRIPT

ENVIRONMENTS = portfolio.ENVIRONMENTS  # ("production", "preproduction", "sandbox")
ENV_ORDER = ("sandbox", "preproduction", "production")
ENV_LABELS = {"sandbox": "Sandbox", "preproduction": "Preproduction", "production": "Production monitor"}
LEGAL_BASES = {"legitimate_interest": "Legitimate interest", "contract": "Contract", "consent": "Consent"}
ATTRIBUTION = {"registry_mapping": "registry mapping (CSP onboarding)", "partner_assertion": "partner assertion",
               "unknown": "unknown"}
RUNTIME_LIMIT = 50

# The scenario layer: named estate scenarios, not commands; the Sandbox's presets.
# `tab` places each in the Sandbox: estate (an event in the simulated estate, published through the source's door)
# or product_call (the selected application calls the selected product). `runs` says what runs today; `until` is
# the viewer-facing line for what doesn't yet; `caption` is viewer copy; `note` is the build note, shown
# only with Build notes on.
SCENARIOS = [
    {"n": 1, "tab": "estate", "title": "SIM swap at a retail store", "actor": "the subscriber, at a retail store", "channel": "retail",
     "mechanism": "scenario_1", "expected": "A SIM change lands in the subscriber's product-scoped fact record, stamped with its source time, and every subscription for the subscriber is governed and delivered.",
     "runs": True, "until": None, "caption": "Publishes to provisioning.order-state as the provisioning system would; one run per 10 s.", "note": None},
    {"n": 2, "tab": "product_call", "title": "The bank checks whether the SIM changed", "actor": "this application", "channel": "API",
     "mechanism": "scenario_2", "expected": "Standard answers swapped; premium adds the channel, the as-of and how current it is; an application without a grant is refused.",
     "runs": True, "until": None, "caption": "Calls the answer service as this application, for the selected product; each call writes its receipt.", "note": None},
    {"n": 3, "tab": "estate", "title": "SIM swap through a dealer, subscriber absent", "actor": "a dealer, without the subscriber", "channel": "dealer",
     "mechanism": "scenario_3", "expected": "A dealer-channel SIM change lands, and every application subscribed to that subscriber is told within a second: each delivery governed at that moment, with its own receipt. An application without a subscription gets nothing.",
     "runs": True, "until": None,
     "caption": "Publishes to provisioning.order-state as the provisioning system would; one run per 10 s. Fan-out shows below.", "note": None},
]
# Scenario 8: the retail channel's in-store assistant checks fiber at a customer's address.
# A Product call, not an estate event: fiber availability is asked of an external fiber-availability source at the answer.
SCENARIO_8 = {"n": 8, "tab": "product_call", "title": "A store checks fiber at the customer's address", "actor": "the in-store assistant",
              "channel": "API", "mechanism": "scenario_8",
              "expected": "Avenida Nove de Julho 3730, Jundiaí: fiber nearby, the nearest terminal and its free ports, read from the "
                          "external fiber-availability source at the answer, with the inventory's generation on the receipt. Rua Barbosa Lima, "
                          "Rio Branco: no network nearby; an expansion request is the next step.",
              "runs": True, "until": None, "caption": "Calls the answer service as the in-store assistant; the source is asked at the answer.",
              "note": None}
# Scenario 7: Alpenmarkt opens a store, then the Saturday rush. Action products, not estate events: each
# step is a call to the gateway as Alpenmarkt's application (product_call.ActionCaller), and the fulfilment layer decides.
# `script` is the demo's order: the store opens, the second can't, the profiles, a till boosted, a
# number no store holds, the store closes (and its sessions end with it). `editable` steps take a till, profile, duration.
ACTION_APPLICATION = "app-alpenmarkt-stores"
SCENARIO_7 = {"n": 7, "tab": "action", "title": "Alpenmarkt opens a store, then the Saturday rush", "actor": "Alpenmarkt's store connectivity application",
              "channel": "API", "mechanism": "scenario_7",
              "expected": "Munich Marienplatz is ordered with its targets, found feasible by the fulfilment layer and activated; the receipt "
                          "holds the promise. Hamburg Altona can't meet the POS latency: the customer is told which target, the receipt keeps "
                          "the network's reasons. Then the rush: a till at the open store is boosted for three hours; a number no store of "
                          "Alpenmarkt's holds is refused, and the refusal is receipted.",
              "runs": True, "until": None,
              "caption": "Calls the gateway as Alpenmarkt's application.",
              "note": "The fulfilment layer is the IBN network-automation platform, called through the fulfilment interface.",
              "script": [
                  {"id": "open-munich", "step": "order-site", "site": "alpen-muc-marienplatz", "title": "Open the Munich store",
                   "says": "Orders connectivity for Munich Marienplatz with its targets (POS within 40 ms, strict segmentation). The layer checks, plans and activates it."},
                  {"id": "open-hamburg", "step": "order-site", "site": "alpen-ham-altona", "title": "Try the second store",
                   "says": "Hamburg Altona can't meet 40 ms for the till: a created order that is not feasible. The customer sees the target; the receipt holds the network's reason."},
                  {"id": "profiles", "step": "list-profiles", "title": "List the quality profiles",
                   "says": "What the fulfilment layer publishes: the profiles a boost may name."},
                  {"id": "boost", "step": "boost-till", "till": "till-marienplatz-1", "editable": True, "title": "The Saturday rush: boost a till",
                   "says": "One point-of-sale terminal at the open store, a profile, a duration. Effective on request; its receipt is linked to the store's order."},
                  {"id": "stranger", "step": "boost-till", "till": "stranger", "title": "Try a till at a store Alpenmarkt doesn't run",
                   "says": "A number no store of Alpenmarkt's holds. Refused before the layer is asked, and receipted."},
                  {"id": "close", "step": "cancel-site", "site": "alpen-muc-marienplatz", "title": "Close the Munich store",
                   "says": "Cancelling the site ends its sessions first, each through the layer and each with its own receipt."},
              ]}
RETAIL_APPLICATIONS = ("app-retail-instore",)  # the operator's own retail channel (route internal)

# The Sandbox's Estate-event levers: every source event, for the selected narrative
# subscriber, each through its source's own door. `family` is what it changes on the record (the products that read
# it are computed from the catalog); `feed` names the readiness lever that holds it back while paused.
LEVERS = [
    {"id": "sim-swap-late", "title": "Late SIM change (newer first, older second)", "door": "provisioning → Kafka",
     "family": "sim_changes", "feed": "provisioning",
     "changes": "Two SIM changes: the newer lands first; the older, published 3 s later, is placed by its source time and moves neither as_of nor merge_time."},
    {"id": "sim-swap-replay", "title": "Replay the subscriber's last SIM change", "door": "provisioning → Kafka",
     "family": "sim_changes", "feed": "provisioning",
     "changes": "Nothing: the same event, byte for byte, is deduplicated by its event_id. The record doesn't change."},
    {"id": "unknown-subscriber", "title": "A number outside the estate", "door": "provisioning → Kafka",
     "family": None, "feed": "provisioning",
     "changes": "Nothing on any record: the event goes to the dead-letter queue (known_subscriber). There is no fact record without a legal basis."},
    {"id": "device-change", "title": "Device change (T8 report)", "door": "exposure function → receiver → Kafka",
     "family": "device_changes", "feed": None,
     "changes": "One device change on the record, with its source time: that the IMSI–IMEI association changed, never the device itself."},
    {"id": "roaming-on", "title": "Roaming on (visited network 208-01)", "door": "exposure function → receiver → Kafka",
     "family": "roaming", "feed": None, "changes": "The roaming state becomes on, with the visited PLMN as received; a country is never stored."},
    {"id": "roaming-off", "title": "Roaming off", "door": "exposure function → receiver → Kafka",
     "family": "roaming", "feed": None, "changes": "The roaming state becomes off."},
    {"id": "forwarding-on", "title": "Call forwarding on (unconditional)", "door": "provisioning → Kafka",
     "family": "call_forwarding", "feed": "provisioning",
     "changes": "A completed order on the call-forwarding service: unconditional forwarding becomes active, with the order's source time."},
    {"id": "forwarding-off", "title": "Call forwarding off", "door": "provisioning → Kafka",
     "family": "call_forwarding", "feed": "provisioning",
     "changes": "A completed order switching the call-forwarding service off: no type active (inactive on the wire)."},
    {"id": "consent-withdraw", "title": "The subscriber objects to fraud prevention (legitimate interest)", "door": "consent platform → receiver → Kafka",
     "family": "legal_basis", "feed": "consent",
     "changes": "The fraud-prevention legal basis becomes withdrawn at the next version. Calls for it are refused (403 PERMISSION_DENIED on the wire; the reason and the version on the receipt)."},
    {"id": "consent-grant", "title": "The legal basis is granted again", "door": "consent platform → receiver → Kafka",
     "family": "legal_basis", "feed": "consent", "changes": "The fraud-prevention legal basis becomes granted at the next version. Calls for it are answered again."},
    {"id": "consent-expire", "title": "The legal basis expires", "door": "consent platform → receiver → Kafka",
     "family": "legal_basis", "feed": "consent", "changes": "The fraud-prevention legal basis becomes expired at the next version: refused like a withdrawal."},
]
LEVER_PURPOSE = "dpv:FraudPreventionAndDetection"  # the purpose the consent levers change


def levers(products: dict) -> list[dict]:
    """Each lever with the products that read what it changes, from the catalog (never typed by hand)."""
    out = []
    for lever in LEVERS:
        fam = lever["family"]
        if fam == "legal_basis":
            reads = [p["name"] for p in products.values() if p.get("purpose") == LEVER_PURPOSE and p.get("kind") != "action"]
        elif fam:
            reads = [p["name"] for p in products.values() if any(f == fam or f.startswith(fam + ".") for f in p.get("fields", []))]
        else:
            reads = []
        out.append({**lever, "read_by": reads})
    return out


SCENARIO_APPLICATIONS = ("app-northstar-fraud", "app-northstar-payments", "app-meridian-fraud", "app-cedar-fraud")  # the SIM Swap story
STORY_PRODUCT = "sim-swap-standard"  # what an application with nothing enabled calls in the Product call: the refusal is the point


def _registry(db, products: dict, context: dict | None) -> dict | None:
    """The field registry, only when the selected product is operator-defined (its contract is generated from it)."""
    product = products.get(context["product_id"]) if context else None
    if not product or not generated_contract(product):
        return None
    return {f["field_id"]: f for f in db["field_registry"].find({"field_id": {"$in": product.get("fields", [])}}, {"_id": 0})}


def product_call_context(products: dict, context: dict | None, registry: dict | None = None) -> dict:
    """Which product the Sandbox's Product call uses, and where it is served: the page's selected product, or the
    story's when nothing is enabled (Meridian), so the refusal shows."""
    product = products.get(context["product_id"]) if context else products.get(STORY_PRODUCT)
    if not product:
        return {"served": False, "reason": "No product to call."}
    root = api_root(product)
    ops = operations(product, registry)  # from its API's adapter and contract
    bounds = next((o["max_age"] for o in ops if o["max_age"]), None) or max_age_bounds()
    adapter = adapter_for(product)
    identifier = adapter.identifier if adapter else "phoneNumber"
    return {"product_id": product["product_id"], "name": product["name"], "served": bool(root), "api_root": root,
            "operations": ops, "max_age": bounds, "identifier": identifier,
            # a location product is called at the script's addresses (coordinates only; the address is the label)
            "locations": [{"key": loc.key, "label": loc.label} for loc in FIBER_SCRIPT] if identifier == "location" else [],
            "reason": None if root else "Push products are called by the operator, not the application: their deliveries arrive with the emission service."}


def origin_label(origin: str | None) -> str:
    """Where a grant came from: the product desk, the application's own request approved there, or a partner's
    TMF931 order (kept as its reference)."""
    if not origin:
        return "origin not recorded"
    if origin.startswith("tmf931:"):
        return f"partner order {origin.split(':', 1)[1]} (TMF931)"
    return {"desk": "granted at the product desk", "access_request": "requested by the application, approved at the product desk",
            "harness": "made by a test fixture"}.get(origin, origin)


def _utc(ts: datetime | None) -> datetime | None:
    return ts if ts is None or ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def header(app: dict, buyers: dict) -> dict:
    """Six separate facts: organisation, application, principal, route, attribution basis, callback."""
    principals = sorted(b["buyer_id"] for b in buyers.values() if b["kind"] == "principal" and not b.get("fleet") and b.get("application_id") == app["buyer_id"])  # an agent of the scripted fleet is listed as an agent
    partner = buyers.get(app.get("partner_id"), {}).get("name")
    callback = app.get("callback") or {}
    return {
        "organisation": buyers.get(app.get("organisation_id"), {}).get("name"),
        "application": app["name"],
        "principal": principals[0] if principals else None,
        "route": app.get("route"), "partner": partner,
        "route_label": f"via {partner}" if app.get("route") == "via_partner"
        else "internal: the operator's own channel" if app.get("route") == "internal" else "direct",
        "attribution_basis": app.get("attribution_basis"),
        "attribution_label": ATTRIBUTION.get(app.get("attribution_basis"), app.get("attribution_basis")),
        "callback_url": callback.get("url"),
        "callback_owner": (f"{partner}'s callback" if callback.get("owner") == "partner" and partner else "the application's own callback")
                          if callback else None,
    }


def default_environment(grants: list[dict]) -> str:
    """Sandbox when the application can test there (the scenarios live there), else wherever it has grants."""
    envs = {g["environment"] for g in grants}
    return next((e for e in ("sandbox", "production", "preproduction") if e in envs), "sandbox")


def product_context(product: dict, grant: dict, dep_rows: dict) -> dict:
    """Product rules resolved for this application: the product's requirements, the grant's terms, kept apart."""
    fresh = product.get("freshness") or {}
    objective = fresh.get("objective_watermark_age_ms")
    return {
        "product_id": product["product_id"], "name": product["name"], "kind": product["kind"], "status": product["status"],
        "next_step": portfolio.NEXT_STEP.get(product["product_id"]),
        "version": product.get("api_version"), "release_id": (product.get("release") or {}).get("release_id"),
        "camara_api": product.get("camara_api"), "event_type": product.get("event_type"), "delivery": product.get("delivery"),
        "contract_mode": product.get("contract_mode"),
        "purpose": portfolio.PURPOSES.get(grant.get("purpose") or product["purpose"], grant.get("purpose") or product["purpose"]),
        "legal_basis": LEGAL_BASES.get(product.get("legal_basis_required"), product.get("legal_basis_required")),
        "freshness": dict(zip(("behaviour", "set_by"), freshness_behaviour(product, grant)), objective_ms=objective),
        "dependencies": [{"name": dep_rows.get(d, {}).get("name", d), "state": dep_rows.get(d, {}).get("watermark", {}).get("state") or "unknown"}
                         for d in product.get("source_dependencies", [])],
        "price": product.get("price"),
        "grant": {"grant_id": grant["grant_id"], "environment": grant["environment"], "test_only": grant.get("test_only", False),
                  "quota": grant.get("quota") or product.get("quota_default"), "origin_label": origin_label(grant.get("origin")),
                  "rating_profile": grant.get("rating_profile") or ("non-billable test" if grant.get("test_only") else product.get("rating_profile")),
                  "valid_from": data.iso(_utc(grant.get("valid_from"))), "valid_to": data.iso(_utc(grant.get("valid_to")))},
    }


def channel(db, app: dict, buyers: dict, grant: dict) -> dict:
    """How the application reaches the operator, for the product context: direct, internal, or via a partner, and
    for a partner's, the order (TMF931) that made this grant: its external id, read from the order the grant names."""
    route = app.get("route")
    partner = buyers.get(app.get("partner_id"), {}).get("name")
    out = {"route": route, "partner": partner, "order_id": None, "external_id": None}
    origin = str(grant.get("origin") or "")
    if route == "via_partner" and origin.startswith("tmf931:"):
        out["order_id"] = origin.split(":", 1)[1]
        order = db["partner_orders"].find_one({"order_id": out["order_id"]}, {"_id": 0, "external_id": 1})
        out["external_id"] = (order or {}).get("external_id")
    return out


def product_label(r: dict, current: str | None) -> str:
    """A receipt names its product from its own snapshot (receipts outlive their product); an older
    receipt with no snapshot falls back to the catalog, and says when the product is gone."""
    if current:
        return current
    if r.get("product_name"):
        return f"{r['product_name']} (deleted product)"
    return f"{r['product_id']} (deleted product)"


def output_id(r: dict) -> str | None:
    """What a receipt is about: the request, the delivery, or, for an action, its session or its site order."""
    if r.get("kind") == "action":
        return r.get("session_id") or r.get("site_order_id") or r.get("request_id")
    return r.get("request_id") or r.get("delivery_id") or r.get("session_id")


def runtime_row(r: dict, names: dict) -> dict:
    return {
        "receipt_id": r["receipt_id"], "kind": r["kind"], "ts": data.iso(_utc(r.get("ts"))),
        "output_id": output_id(r),
        "event": (r.get("action") or {}).get("event"),
        "product": product_label(r, names.get(r["product_id"])), "caller": r.get("caller"),
        "principal": r.get("principal_id"), "traffic": r.get("traffic"),
        "authorization": (r.get("authorization") or {}).get("decision"), "readiness": (r.get("readiness") or {}).get("state"),
        "result": (r.get("result") or {}).get("state"), "transport": (r.get("transport") or {}).get("state"),
        "rating": (r.get("rating") or {}).get("state"),
    }


def workspace(db, application_id: str, env: str | None = None, product_id: str | None = None, now: datetime | None = None,
              layer_status: dict | None = None) -> dict | None:
    buyers = {b["buyer_id"]: b for b in db["buyers"].find({}, {"_id": 0})}
    app = buyers.get(application_id)
    if not app or app.get("kind") != "application":
        return None
    p = portfolio.portfolio(db, now)
    dep_rows = {d["dependency_id"]: d for d in p["dependencies"]}
    products = {x["product_id"]: x for x in db["products"].find({}, {"_id": 0})}
    names = {k: v["name"] for k, v in products.items()}
    every = list(db["grants"].find({"application_id": application_id}, {"_id": 0}))
    grants = [g for g in every if g.get("status") == "active"]
    env = env if env in ENVIRONMENTS else default_environment(grants)

    here = portfolio.ordered([g for g in grants if g["environment"] == env and g["product_id"] in products], "product_id", portfolio.PRODUCT_ORDER)
    enabled = [{"product_id": g["product_id"], "name": names[g["product_id"]], "kind": products[g["product_id"]]["kind"],
                "status": products[g["product_id"]]["status"], "test_only": g.get("test_only", False), "grant_id": g["grant_id"],
                "quota": g.get("quota") or products[g["product_id"]].get("quota_default"), "origin_label": origin_label(g.get("origin"))} for g in here]
    # Sandbox is a public beta. Every published product (sandbox, certified, live) is callable here under
    # the implicit sandbox-default entitlement, beside the application's explicit grants (which win)
    granted = {g["product_id"] for g in here}
    beta = [{"product_id": x["product_id"], "name": x["name"], "kind": x["kind"], "status": x["status"],
             "quota": x.get("quota_default") or IMPLICIT_QUOTA}
            for x in portfolio.ordered([x for x in products.values() if x["status"] in ("sandbox", "certified", "live")
                                        and x["product_id"] not in granted and x.get("delivery") != "action"],
                                       "product_id", portfolio.PRODUCT_ORDER)] if env == "sandbox" else []
    chosen = next((g for g in here if g["product_id"] == product_id), here[0] if here else None)
    context = product_context(products[chosen["product_id"]], chosen, dep_rows) if chosen else None
    if context:
        context["channel"] = channel(db, app, buyers, chosen)

    subscription = None
    subs = deliveries.subscriptions(db, application_id, env)
    if subs or (context and context["kind"] == "subscription"):
        event_type = (context or {}).get("event_type") or next((products[s["product_id"]].get("event_type") for s in subs
                                                                   if s["product_id"] in products), None)
        subscription = {"registered": any(s["status"] == "active" for s in subs), "event_type": event_type, "subscriptions": subs}

    receipts = list(db["receipts"].find({"application_id": application_id, "environment": env}, {"_id": 0}).sort("ts", -1).limit(RUNTIME_LIMIT))
    return {
        "application_id": application_id,
        "header": header(app, buyers),
        "environment": env,
        "environments": [{"key": e, "label": ENV_LABELS[e], "grants": sum(1 for g in grants if g["environment"] == e)} for e in ENV_ORDER],
        "enabled": enabled,
        "sandbox_beta": beta,
        "context": context,
        # The Request and Response panels' shapes before a run, from the selected product's own operation
        "sample": sample_data.sample(products[context["product_id"]], _registry(db, products, context), env) if context else None,
        "subscription": subscription,
        "scenarios": SCENARIOS if env == "sandbox" and application_id in SCENARIO_APPLICATIONS else [],
        "scenario_scope": application_id in SCENARIO_APPLICATIONS,
        "product_call": product_call_context(products, context, _registry(db, products, context))
        if env == "sandbox" and application_id in SCENARIO_APPLICATIONS else None,
        "levers": levers(products) if env == "sandbox" and application_id in SCENARIO_APPLICATIONS else [],
        "runtime": [runtime_row(r, names) for r in receipts],
        "fan_out": deliveries.fan_out(db, application_id, env, now) if subs else None,
        "access": access_requests(products, every, application_id) if env == "preproduction" else None,
        # scenario 8: the in-store assistant's Product call, with the script's locations
        "fiber_call": {**product_call_context(products, context), "preset": SCENARIO_8}
        if env == "sandbox" and application_id in RETAIL_APPLICATIONS and context else None,
        "partner_orders": partner_orders(products, every, app, buyers) if env == "production" else None,
        # Alpenmarkt's Sites, Sessions and the fulfilment card, and scenario 7 in its Sandbox
        "actions": action_data.actions(db, application_id, env, layer_status) if env in ("sandbox", "production") and application_id == ACTION_APPLICATION else None,
        "action_call": action_call_context() if env in ("sandbox", "production") and application_id == ACTION_APPLICATION else None,
    }


def app_runtime(db, application_id: str, env: str | None = None, now: datetime | None = None) -> dict | None:
    """The runtime ledger alone: the rows `workspace()` carries, for the page to poll every 2 s. Each row also
    names the principal (the agent or the presenter) and whether it was fleet traffic (`runtime_row`). None: no such application."""
    app = db["buyers"].find_one({"buyer_id": application_id, "kind": "application"}, {"_id": 0, "buyer_id": 1})
    if app is None:
        return None
    grants = list(db["grants"].find({"application_id": application_id, "status": "active"}, {"_id": 0, "environment": 1}))
    env = env if env in ENVIRONMENTS else default_environment(grants)
    receipts = list(db["receipts"].find({"application_id": application_id, "environment": env}, {"_id": 0}).sort("ts", -1).limit(RUNTIME_LIMIT))
    names = {p["product_id"]: p["name"] for p in db["products"].find({"product_id": {"$in": sorted({r["product_id"] for r in receipts})}},
                                                                    {"_id": 0, "product_id": 1, "name": 1})}
    return {"application_id": application_id, "environment": env, "as_of": data.iso(now or datetime.now(timezone.utc)),
            "runtime": [runtime_row(r, names) for r in receipts]}


def action_call_context() -> dict:
    """Scenario 7's script, and the choices a boost takes (the layer's profiles; the durations the console offers)."""
    from services.dashboard.product_call import BOOST_DURATIONS, BOOST_PROFILES

    return {"preset": SCENARIO_7, "profiles": list(BOOST_PROFILES),
            "durations": [{"seconds": k, "label": v} for k, v in BOOST_DURATIONS.items()]}


def access_requests(products: dict, grants: list[dict], application_id: str) -> dict | None:
    """Preproduction: the products open there (certified, live) this application has no grant for,
    which it may ask to test, and its requests awaiting the desk. The request is the application's own act, simulated
    here; the operator approves it on the line's Release page."""
    if application_id == STUDIO_APP:
        return None
    held = {g["product_id"]: g for g in grants if g["environment"] == "preproduction" and g.get("status") in ("active", "pending")}
    open_here = [p for p in portfolio.ordered([p for p in products.values() if p["status"] in ("certified", "live")
                                               and p.get("delivery") != "action"], "product_id", portfolio.PRODUCT_ORDER)]
    return {"requestable": [{"product_id": p["product_id"], "name": p["name"], "status": p["status"],
                             "line": p.get("product_line") or p["product_id"]} for p in open_here if p["product_id"] not in held],
            "pending": [{"product_id": g["product_id"], "name": products.get(g["product_id"], {}).get("name", g["product_id"]),
                         "grant_id": g["grant_id"], "requested_at": data.iso(_utc(g.get("requested_at"))),
                         "line": products.get(g["product_id"], {}).get("product_line") or g["product_id"]}
                        for g in held.values() if g["status"] == "pending"]}


def partner_orders(products: dict, grants: list[dict], app: dict, buyers: dict) -> dict | None:
    """Production, for an application routed through a partner: the live products it holds no production
    grant for, which its partner may order for it through TMF931, and what the partner's orders hold for it. The order
    is the partner's act, simulated here; it makes the grant at the desk's TMF931 door, with no approval by hand."""
    partner = buyers.get(app.get("partner_id"))
    if app.get("route") != "via_partner" or not partner:
        return None
    production = [g for g in grants if g["environment"] == "production" and g.get("status") in ("active", "pending")]
    held = {g["product_id"] for g in production}
    live = portfolio.ordered([p for p in products.values() if p["status"] == "live" and p.get("delivery") != "action"],
                             "product_id", portfolio.PRODUCT_ORDER)
    return {"partner": partner["name"], "partner_id": partner["buyer_id"],
            "orderable": [{"product_id": p["product_id"], "name": p["name"], "line": p.get("product_line") or p["product_id"]}
                          for p in live if p["product_id"] not in held],
            "ordered": [{"product_id": g["product_id"], "name": products.get(g["product_id"], {}).get("name", g["product_id"]),
                         "grant_id": g["grant_id"], "order_id": g["origin"].split(":", 1)[1], "status": g["status"],
                         "valid_from": data.iso(_utc(g.get("valid_from")))}
                        for g in production if str(g.get("origin", "")).startswith("tmf931:")]}


def trace(db, receipt_id: str) -> dict | None:
    """The five-dimension trace of one receipt. Rendered as recorded, never reconstructed."""
    r = db["receipts"].find_one({"receipt_id": receipt_id}, {"_id": 0})
    if not r:
        return None
    buyers = {b["buyer_id"]: b for b in db["buyers"].find({}, {"_id": 0, "buyer_id": 1, "name": 1})}
    product = db["products"].find_one({"product_id": r["product_id"]}, {"_id": 0, "name": 1}) or {}
    auth, ready, result, transport, rating = (r.get(k) or {} for k in ("authorization", "readiness", "result", "transport", "rating"))
    answer = result.get("answer_snapshot")
    as_of = {k: data.iso(_utc(v)) for k, v in (ready.get("as_of") or r.get("facts_as_of") or {}).items()}
    return {
        "receipt_id": r["receipt_id"], "kind": r["kind"], "ts": data.iso(_utc(r.get("ts"))), "environment": r["environment"],
        "output_id": output_id(r),
        "product": product_label(r, product.get("name")), "product_line": r.get("product_line"), "caller": r.get("caller"),
        # the entitlement relied on: a grant, or the implicit sandbox-default / studio-default (a sentinel)
        "grant_id": r.get("grant_id"), "entitlement": r.get("entitlement"),
        "api_version": r.get("api_version"), "release_id": r.get("release_id"),
        "principal": r.get("principal_id"), "route": r.get("route"), "attribution_basis": r.get("attribution_basis"),
        "token_id": r.get("token_id"),  # the token the call was made with (its issue is a credential event)
        "partner": buyers.get(r.get("partner_id"), {}).get("name"),
        "dimensions": {
            "authorization": {"caption": explain.caption("authorization", r), "state": auth.get("decision"), "reasons": auth.get("reasons") or [], "policy_version": auth.get("policy_version"),
                              "legal_basis": r.get("legal_basis")},
            "readiness": {"caption": explain.caption("readiness", r), "state": ready.get("state"), "watermark_age_ms": ready.get("watermark_age_ms"), "objective_ms": ready.get("objective_ms"),
                          "as_of": as_of, "source_lag_ms": ready.get("source_lag_ms"), "held_ms": ready.get("held_ms"), "late": ready.get("late"),
                          "dependencies": [{"dependency_id": k, **v, "caption": explain.dependency_caption(v.get("state"))}
                                           for k, v in (ready.get("dependencies") or {}).items()],
                          "inventory_version": ready.get("inventory_version")},
            "result": {"caption": explain.caption("result", r), "state": result.get("state"), "data_status": result.get("data_status")},
            "transport": {"caption": explain.caption("transport", r), "state": transport.get("state"), "http_status": transport.get("http_status"), "error_code": transport.get("error_code"),
                          "correlation_id": transport.get("correlation_id"), "attempt": transport.get("attempt"),
                          "source": transport.get("source")},  # the call to the system of record
            "rating": {"caption": explain.caption("rating", r), "state": rating.get("state"), "unit": rating.get("unit"), "quantity": rating.get("quantity"), "amount": rating.get("amount"),
                       "currency": rating.get("currency"), "rating_profile": rating.get("rating_profile"), "reason": rating.get("reason"),
                       "cost_centre": rating.get("cost_centre")},
        },
        "answer": {"lines": studio.json_lines(answer, set()), "raw": json.dumps(answer, indent=2)} if answer is not None else None,
        "sources_read": r.get("sources_read") or [],
        "subscriber_ref": r.get("subscriber_ref"),
        "action": action_trace(r) if r["kind"] == "action" else None,
        "delivery": deliveries.delivery_detail(db, r["delivery_id"]) if r["kind"] == "delivery" and r.get("delivery_id") else None,
    }


def action_trace(r: dict) -> dict:
    """What an action receipt holds beyond the five dimensions: the event and the outcome the application was
    given, what was promised, and what the fulfilment layer said, verbatim. Its reasons name the layer's inventory:
    they are on the receipt, in this trace, and never on the wire."""
    act, result = r.get("action") or {}, r.get("result") or {}
    held = result.get("fulfilment") or {}
    return {"event": act.get("event"), "outcome": act.get("outcome"), "site_order_id": r.get("site_order_id"),
            "session_id": r.get("session_id"), "promised": result.get("promised"),
            "layer": {k: held.get(k) for k in ("layer", "intent_ref", "plan_ref", "overlay_ref", "state") if held.get(k)} or None,
            "reasons": held.get("reasons") or []}
