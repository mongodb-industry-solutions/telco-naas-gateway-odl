"""The options of "Run single event" on a customer application's page.

Each option names a route the console already has, with its query, so the page runs one with a single POST and shows
what came back: a Product call (a request product enabled here, or the number the operator doesn't hold), a scenario
or an Estate-event lever (a source event), a feed pause, or one of Alpenmarkt's action calls. Read-only: this module
describes the calls, and the routes make them under their own guards.

- A request product enabled in the page's environment (an explicit grant; in sandbox, the public beta's too) is an
  option by its name, on the applications the Product call serves. A product composed in the Studio and granted here
  appears in the list the same way.
- Source events (the SIM change, the device change, roaming on and off, the legal-basis events) and the feed pauses
  belong to the SIM Swap story's applications, in sandbox or production; the preproduction page has none.
- Alpenmarkt has its three action calls, in the page's environment: sandbox or production (its products
  are live, with production grants; a preproduction page has none).
- The Retail · In-store assistant calls its request product at the script's first address.
"""

from __future__ import annotations

from services.dashboard.data import portfolio, workspace
from services.dashboard.data.workspace import ACTION_APPLICATION, RETAIL_APPLICATIONS, SCENARIO_APPLICATIONS
from services.dashboard.product_call import STRANGER, UNKNOWN_NUMBER
from services.dashboard.scenarios import ESTATE_ENVIRONMENTS
from sim.identity import NARRATIVE_SUBSCRIBER, subscriber_id

SUBSCRIBER = subscriber_id(NARRATIVE_SUBSCRIBER)  # Ana: every option runs for her (the narrative's subscriber)
PRODUCT_CALL_APPLICATIONS = (*SCENARIO_APPLICATIONS, *RETAIL_APPLICATIONS)
SITE_OPENED, SITE_BOOSTED = "alpen-muc-pasing", "alpen-muc-marienplatz"
TILL_BOOSTED, BOOST_PROFILE, BOOST_SECONDS = "till-marienplatz-1", "QOS_M", 300  # five minutes: the profile's own minimum

# The estate options, in the page's order: (id, label, lever, group). A lever's label is its own title in
# `workspace.LEVERS` where it has one; the others carry their own words.
SOURCE_EVENTS = (
    ("sim-change", "SIM change at a retail store", None, "source"),
    ("device-change", "Device change", "device-change", "source"),
    ("roaming-on", "Roaming on", "roaming-on", "source"),
    ("roaming-off", "Roaming off", "roaming-off", "source"),
    ("consent-withdraw", None, "consent-withdraw", "legal_basis"),
    ("consent-expire", None, "consent-expire", "legal_basis"),
    ("consent-grant", None, "consent-grant", "legal_basis"),
)
FEEDS = (("pause-consent", "Pause the consent feed", "consent"), ("pause-provisioning", "Pause the provisioning feed", "provisioning"))


def option(id: str, label: str, group: str, kind: str, path: str, query: dict, environment: str) -> dict:
    return {"id": id, "label": label, "group": group, "kind": kind, "environment": environment,
            "run": {"method": "POST", "path": path, "query": query}}


def request_products(db, application_id: str, env: str, products: dict) -> list[dict]:
    """The request products callable from this application in `env`, in the portfolio's order: its explicit grants, and
    in sandbox the public beta's (the Sandbox's own list, `workspace.workspace`)."""
    grants = [g for g in db["grants"].find({"application_id": application_id, "environment": env, "status": "active"}, {"_id": 0})
              if g["product_id"] in products]
    ids = {g["product_id"] for g in grants}
    if env == "sandbox":
        ids |= {p["product_id"] for p in products.values() if p["status"] in ("sandbox", "certified", "live") and p.get("delivery") != "action"}
    return [p for p in portfolio.ordered([products[i] for i in ids], "product_id", portfolio.PRODUCT_ORDER) if p["kind"] == "request"]


def events(db, application_id: str, env: str | None = None) -> dict | None:
    app = db["buyers"].find_one({"buyer_id": application_id, "kind": "application"}, {"_id": 0})
    if app is None:
        return None
    grants = list(db["grants"].find({"application_id": application_id, "status": "active"}, {"_id": 0}))
    env = env if env in workspace.ENVIRONMENTS else workspace.default_environment(grants)
    products = {p["product_id"]: p for p in db["products"].find({}, {"_id": 0})}
    levers = {x["id"]: x for x in workspace.LEVERS}
    story = application_id in SCENARIO_APPLICATIONS
    out: list[dict] = []

    if application_id == ACTION_APPLICATION:
        if env not in ("sandbox", "production"):
            return {"application_id": application_id, "environment": env, "options": []}
        common = {"app": application_id, "env": env}
        out += [
            option("order-site", "Open a store (Munich Pasing)", "action", "action", "/api/action-call",
                   {**common, "step": "order-site", "site": SITE_OPENED}, env),
            option("boost-till", "Boost a till (Munich Marienplatz)", "action", "action", "/api/action-call",
                   {**common, "step": "boost-till", "till": TILL_BOOSTED, "profile": BOOST_PROFILE, "duration": str(BOOST_SECONDS)}, env),
            option("boost-stranger", "Boost a till at a store Alpenmarkt doesn't run", "action", "action", "/api/action-call",
                   {**common, "step": "boost-till", "till": STRANGER, "profile": BOOST_PROFILE, "duration": str(BOOST_SECONDS)}, env),
        ]
        return {"application_id": application_id, "environment": env, "options": out}

    callable_here = request_products(db, application_id, env, products) if application_id in PRODUCT_CALL_APPLICATIONS else []
    for p in callable_here:
        ctx = workspace.product_call_context(products, {"product_id": p["product_id"]}, workspace._registry(db, products, {"product_id": p["product_id"]}))
        if not ctx.get("served"):
            continue
        query = {"app": application_id, "env": env, "product": p["product_id"], "operation": ctx["operations"][0]["id"],
                 "subscriber": SUBSCRIBER}
        if ctx["locations"]:  # a location product is called at the script's first address (scenario 8)
            query["location"] = ctx["locations"][0]["key"]
        out.append(option(f"call-{p['product_id']}", p["name"], "request", "product_call", "/api/product-call", query, env))

    if story and env in ESTATE_ENVIRONMENTS:
        base = {"app": application_id, "env": env, "subscriber": SUBSCRIBER}
        for id, label, lever, group in SOURCE_EVENTS:
            if lever is None:
                out.append(option(id, label, group, "scenario", "/api/scenarios/1/run", base, env))
            else:
                out.append(option(id, label or levers[lever]["title"], group, "lever", f"/api/estate/{lever}/run", base, env))
        out += [option(id, label, "feed", "feed", f"/api/feeds/{feed}/pause", {}, env) for id, label, feed in FEEDS]
    first = next((o for o in out if o["kind"] == "product_call"), None)
    if story and first:  # the number the operator doesn't hold: the first request product, a 404 with its receipt
        out.append(option("unknown-number", "A request for a number the operator doesn't hold", "edge", "product_call",
                          "/api/product-call", {**first["run"]["query"], "subscriber": UNKNOWN_NUMBER}, env))
    return {"application_id": application_id, "environment": env, "options": out}
