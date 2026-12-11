"""Network Gateway console backend: read-only JSON for the Next.js front end (frontend/).

The console's pages belong to the front end: `/` portfolio & customers, `/studio` (the product desk's pages),
`/app/[id]` the application workspace, `/subscriber/[hash]`, `/operations`, `/ops` diagnostics and `/architecture`.
This app serves what they read: `/api/*` (one route per region, plain dicts from the `data` package), `/events`
(server-sent events from a change stream), `POST /api/scenarios/{n}/run` and `POST /api/estate/{lever}/run` (the
console's only publishing paths, scenarios.py), `POST /api/product-call` (the Sandbox's call to the answer service
over HTTP: the answer service writes the receipt, never the console), `/api/feeds` (the readiness levers,
feeds.py: the console's only power over the processors) and `POST /api/desk/*` (the Studio's writes, sent to the
desk over HTTP from desk.py; the desk writes, never the console). The Studio's pages read `/api/studio/*`.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, StreamingResponse

from services.dashboard import assistant as ledger_assistant, data, fleet as fleet_door, live, maintenance
from services.dashboard.data import agents, customers, deliveries, documents, events as run_events, exceptions, landing, portfolio, settlement, studio, subscriber, workspace
from services.dashboard.desk import Desk, desk_status
from services.dashboard.feeds import HOSTED_REFUSAL, Feeds, hosted
from services.dashboard.product_call import ACTION_APPLICATION, ActionCaller, ProductCaller, answer_status, layer_status
from services.dashboard.data.portfolio import APPLICATION_ORDER, ordered
from services.dashboard.scenarios import ANA_HASH, LeverRunner, PartnerCallback, ScenarioRunner, test_subscribers

RangeKey = Query("24h", pattern="^(1h|24h|7d)$")


def nav_applications(db) -> list[dict]:
    buyers = {b["buyer_id"]: b for b in db["buyers"].find({}, {"_id": 0, "buyer_id": 1, "kind": 1, "name": 1, "organisation_id": 1, "partner_id": 1, "internal": 1, "fleet": 1})}
    return [{"application_id": b["buyer_id"], "name": b["name"],
             "organisation": buyers.get(b.get("organisation_id"), {}).get("name"),
             "partner": buyers.get(b.get("partner_id"), {}).get("name")}
            for b in ordered([b for b in buyers.values() if b["kind"] == "application" and not b.get("internal") and not b.get("fleet")],
                             "buyer_id", APPLICATION_ORDER)]  # the operator's own test application is not a customer; the agent fleet's applications are on /agents


def create_app(get_db, live_source: live.Source | None = None, runner: ScenarioRunner | None = None,
               caller: ProductCaller | None = None, levers: LeverRunner | None = None, feeds: Feeds | None = None,
               partner: PartnerCallback | None = None, desk: Desk | None = None, actor: ActionCaller | None = None) -> FastAPI:
    """`get_db` returns the database handle; tests pass a fake, backend/main.py passes MONGODB_URI_READONLY's.

    `live_source` feeds `/events` (change streams; None means live updates are unavailable). `runner` runs the
    estate scenarios and `levers` the Estate-event levers, the console's only publishing paths (scenarios.py); `feeds`
    pauses and resumes a source feed (feeds.py); `desk` sends the Studio's writes to the desk (desk.py). None of
    them writes to the database.
    """
    runner = runner or ScenarioRunner()
    caller = caller or ProductCaller()
    levers = levers or LeverRunner()
    feeds = feeds or Feeds()
    partner = partner or PartnerCallback()
    desk = desk or Desk()
    actor = actor or ActionCaller()
    app = FastAPI(title="Network Gateway console", docs_url=None, redoc_url=None)
    if hosted():  # a hosted pod: the last user action is stamped to a local file (services/dashboard/maintenance.py)
        app.add_middleware(maintenance.ActivityStamp, stamp=maintenance.Stamper().stamp)

    @app.get("/events")
    async def events(request: Request, subscriber: str):
        """Server-sent events for one fact record: a `fact` message per change, a comment as heartbeat."""
        if live_source is None:
            raise HTTPException(503, "live updates are unavailable")
        doc = await run_in_threadpool(lambda: get_db()["subscriber_facts"].find_one({"identifiers.msisdn_hash": subscriber}, {"_id": 1}))
        if not doc:
            raise HTTPException(404, "no fact record for that hash")

        async def stream():
            yield live.sse("ready", {"subscriber_id": doc["_id"]})
            changes = live_source("subscriber_facts", live.subscriber_pipeline(doc["_id"]))
            try:
                async for change in changes:
                    if await request.is_disconnected():
                        break
                    yield live.HEARTBEAT if change is None else live.sse("fact", live.fact_message(change))
            finally:
                await changes.aclose()

        return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})  # no-transform: proxies must not gzip (buffer) the stream

    def scenario_result(n: int, application_id: str, env: str, subscriber: str) -> dict:
        result = runner.run(n, application_id, env, subscriber)
        workspace = data.workspace_processors()
        proc = workspace["processors"].get("sim-change")
        # three-valued: None when the workspace could not be read or sim-change is not listed, so the page never takes an
        # unknown for "paused" (Run single event skips its wait only on False)
        running = None if workspace.get("error") or not proc else proc.get("state") == "STARTED"
        return {**result, "ingest_running": running}

    def operations_view(kind: str) -> dict:
        db = get_db()
        exc = exceptions.exceptions(db)
        counts = {"all": len(exc), "operational": exceptions.operational_count(exc)}
        counts["workflow"] = counts["all"] - counts["operational"]
        return {"kind": kind, "counts": counts, "exceptions": exc, "shown": [e for e in exc if kind == "all" or e["kind"] == kind],
                "dependencies": portfolio.portfolio(db)["dependencies"], "processors": data.workspace_processors()["processors"],
                "answer_service": answer_status(), "delivery_health": deliveries.health(db)}

    # JSON routes, one per region
    @app.get("/api/portfolio")
    def api_portfolio():
        return portfolio.portfolio(get_db())

    @app.get("/api/studio")
    def api_studio(product: str | None = None, op: str | None = None):
        return studio.studio(get_db(), product, op)

    @app.get("/api/app/{application_id}")
    def api_app(application_id: str, env: str | None = Query(None, pattern="^(sandbox|preproduction|production)$"), product: str | None = None):
        if application_id == ACTION_APPLICATION:  # a session past its duration is asked about, so it ends as the layer answers
            actor.refresh_expired(get_db(), application_id, env or "sandbox", datetime.now(timezone.utc))
        w = workspace.workspace(get_db(), application_id, env, product, layer_status=layer_status() if application_id == ACTION_APPLICATION else None)
        if w is None:
            raise HTTPException(404, f"no application {application_id}")
        # the Sandbox links to the selected test subscriber's record (Ana by default)
        out = {**w, "ana_href": f"/subscriber/{ANA_HASH}", "test_subscribers": test_subscribers(), "feeds": feeds.status()}
        if w.get("product_call"):
            out["product_call"] = {**w["product_call"], "answer_service": answer_status()}
        if w.get("fiber_call"):
            out["fiber_call"] = {**w["fiber_call"], "answer_service": answer_status()}
        # the presenter calls as itself; the application's suspended agents are refused
        out["agents_suspended"] = agents.suspended_agents(get_db(), application_id)
        return out

    # -- the demo flow's read routes: the Customers page, an application's live ledger and its single events --
    @app.get("/api/landing/text")
    def api_landing_text():
        """The landing pages' text that lives in a file (steps 1 to 3), read on every request: edit, then reload."""
        return landing.texts()

    @app.get("/api/customers")
    def api_customers():
        return customers.customers(get_db())

    @app.get("/api/customers/runtime")
    def api_customers_runtime():
        """The latest fleet receipts across the applications (the page polls it every 2 s while it is visible)."""
        return {**customers.runtime(get_db()), "fleet": fleet_door.fleet_status()}  # reading the fleet is also what keeps it calling

    @app.get("/api/app/{application_id}/runtime")
    def api_app_runtime(application_id: str, env: str | None = Query(None, pattern="^(sandbox|preproduction|production)$")):
        r = workspace.app_runtime(get_db(), application_id, env)
        if r is None:
            raise HTTPException(404, f"no application {application_id}")
        return {**r, "fleet": fleet_door.fleet_status()}  # the fleet's run is Simulate requests' progress

    @app.get("/api/app/{application_id}/events")
    def api_app_events(application_id: str, env: str | None = Query(None, pattern="^(sandbox|preproduction|production)$")):
        e = run_events.events(get_db(), application_id, env)
        if e is None:
            raise HTTPException(404, f"no application {application_id}")
        return e

    @app.get("/api/app/{application_id}/delivery")
    def api_app_delivery(application_id: str, env: str = Query(..., pattern="^(sandbox|preproduction|production)$"),
                         product: str = Query(..., min_length=1), events: str = Query(..., min_length=1)):
        """The delivery a single source event caused for this application's product, and its receipt once it has one:
        Run single event asks until the gateway has delivered (or nothing was sent), then selects that receipt."""
        return deliveries.for_events(get_db(), application_id, env, product, [e for e in events.split(",") if e])

    @app.post("/api/app/{application_id}/simulate")
    def api_app_simulate(application_id: str):
        """"Simulate requests": this application's agents, for 30 s, through the fleet process (fleet traffic: rated where
        its products are live in production, and out of a rehearsal's fingerprint). The console writes nothing."""
        buyer = get_db()["buyers"].find_one({"buyer_id": application_id, "kind": "application"}, {"_id": 0, "buyer_id": 1})
        if buyer is None:
            raise HTTPException(404, f"no application {application_id}")
        return fleet_door.run(seconds=fleet_door.SIMULATE_SECONDS, rate=None, applications=[application_id])

    # -- the Agents view: read-only here; suspend and restore go to the desk, "call now" to the fleet ----
    @app.get("/api/agents")
    def api_agents():
        from datetime import datetime, timezone

        return agents.agents_view(get_db(), datetime.now(timezone.utc), fleet_door.fleet_status())

    @app.get("/api/agents/about")
    def api_agents_about():
        """The explainer page: live counts by pillar, and the last fleet check's report if one ran here."""
        import json as _json
        from datetime import datetime, timezone

        from services.answer.auth import demo_dir

        try:
            report = _json.loads((demo_dir() / "fleet-report.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            report = None
        return agents.about(get_db(), datetime.now(timezone.utc), report)

    # -- "Ask the ledger": the assistant answers; every cited receipt is checked to exist here -----------
    @app.get("/api/assistant/status")
    def api_assistant_status():
        return ledger_assistant.status()

    @app.post("/api/assistant/ask")
    async def api_assistant_ask(request: Request):
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(400, "The request body isn't JSON.") from None
        page = body.get("page") if isinstance(body.get("page"), dict) else None
        return await run_in_threadpool(ledger_assistant.ask, get_db(), str(body.get("question") or ""), page)

    # -- Settlement: the usage rollups by period and line; every figure's receipts --------------------------
    @app.get("/api/settlement")
    def api_settlement(period: str = Query("today", pattern="^(today|7d|month)$")):
        from datetime import datetime, timezone

        return settlement.settlement(get_db(), datetime.now(timezone.utc), period)

    @app.get("/api/settlement/receipts")
    def api_settlement_receipts(request: Request, period: str = Query("today", pattern="^(today|7d|month)$")):
        """The receipts behind one figure: the same selection over each day's own cut-off, so the count is the figure."""
        from datetime import datetime, timezone

        sel = {k: request.query_params[k] for k in settlement.SELECTORS if request.query_params.get(k)}
        return settlement.receipts(get_db(), datetime.now(timezone.utc), period, sel)

    @app.get("/api/agents/{principal_id}")
    def api_agent(principal_id: str):
        from datetime import datetime, timezone

        v = agents.agents_view(get_db(), datetime.now(timezone.utc), fleet_door.fleet_status(), only=principal_id)
        if not v["agents"]:
            raise HTTPException(404, f"no agent {principal_id}")
        return {**v["agents"][0], "fleet": v["fleet"]}

    @app.post("/api/agents/run")
    def api_agents_run():
        """Start a 60-second fleet run (the fleet process runs; the console writes nothing)."""
        return fleet_door.run()

    @app.post("/api/agents/{principal_id}/call")
    def api_agent_call(principal_id: str):
        return fleet_door.call_now(principal_id)

    @app.get("/api/trace/{receipt_id}")
    def api_trace(receipt_id: str):
        t = workspace.trace(get_db(), receipt_id)
        if t is None:
            raise HTTPException(404, f"no receipt {receipt_id}")
        return t

    @app.get("/api/subscriber/{msisdn_hash}")
    def api_subscriber(msisdn_hash: str):
        s = subscriber.subscriber(get_db(), msisdn_hash)
        if s is None:
            raise HTTPException(404, "no fact record for that hash")
        return s

    # Read-only routes for the Next.js front end, like every route above.
    @app.get("/api/nav")
    def api_nav():
        db = get_db()
        return {"applications": nav_applications(db), "operational_exceptions": exceptions.operational_count(exceptions.exceptions(db))}

    @app.get("/api/operations")
    def api_operations(kind: str = Query("all", pattern="^(all|operational|workflow)$")):
        return operations_view(kind)

    @app.get("/api/studio/operations")
    def api_studio_operations(product: str):
        """Each operation's own summary and description from the imported CAMARA spec (the Studio's hover text)."""
        p = get_db()["products"].find_one({"product_id": product}, {"_id": 0})
        if p is None:
            raise HTTPException(404, f"no product {product}")
        c = studio.contract(p)
        if not c["available"]:
            return {"product_id": product, "available": False, "reason": c["reason"], "operations": []}
        return {"product_id": product, "available": True, "source": c["source"], "pin": c["pin"],
                "operations": [{k: o.get(k) for k in ("operation_id", "method", "path", "summary", "description")} for o in c["operations"]]}

    @app.get("/api/studio/field")
    def api_studio_field(field_id: str, product: str | None = None):
        db = get_db()
        f = studio.field_detail(db, field_id)
        if f is None:
            raise HTTPException(404, f"no field {field_id}")
        selected = bool(product) and field_id in ((db["products"].find_one({"product_id": product}, {"fields": 1}) or {}).get("fields") or [])
        return {"field": f, "selected": selected}

    # The Studio's pages. Reads here; every write goes to the desk through desk.py.
    @app.get("/api/studio/lines")
    def api_studio_lines():
        return {"lines": studio.lines(get_db()), "desk": desk_status()}

    @app.get("/api/studio/registry")
    def api_studio_registry():
        return studio.registry_view(get_db())

    @app.get("/api/studio/compose")
    def api_studio_compose(field: str | None = None):
        return {**studio.compose_options(get_db(), field), "desk": desk_status()}

    @app.get("/api/studio/line/{line}")
    def api_studio_line(line: str, tier: str | None = None, op: str | None = None):
        v = studio.line_view(get_db(), line, tier, op)
        if v is None:
            raise HTTPException(404, f"no product line {line}")
        return {**v, "desk": desk_status()}

    @app.get("/api/studio/line/{line}/preview")
    def api_studio_draft_preview(line: str, tier: str | None = None, op: str | None = None, fields: str | None = None,
                                 forms: str | None = None):
        """The Sources page's live preview from an unsaved selection (fields=a,b · forms=a:raw,b:boolean)."""
        chosen = None if fields is None else [f for f in fields.split(",") if f]
        given = dict(x.split(":", 1) for x in (forms or "").split(",") if ":" in x)
        v = studio.draft_preview(get_db(), line, tier, op, chosen, given)
        if v is None:
            raise HTTPException(404, f"no product line {line}")
        return v

    @app.post("/api/desk/lines")
    async def api_desk_compose(request: Request):
        return desk.compose(await body_of(request))

    @app.post("/api/desk/lines/{line}/edit/{step}")
    async def api_desk_edit(line: str, step: str, request: Request):
        return desk.edit(line, step, await body_of(request))

    @app.post("/api/desk/lines/{line}/remove")
    def api_desk_remove(line: str):
        return desk.remove(line)

    @app.post("/api/desk/lines/{line}/keep")
    def api_desk_keep(line: str):
        return desk.keep(line)

    @app.post("/api/desk/baseline")
    def api_desk_baseline():
        return desk.baseline()

    @app.post("/api/desk/lines/{line}/validate")
    def api_desk_validate(line: str):
        return desk.validate(line)

    @app.post("/api/desk/lines/{line}/promote")
    async def api_desk_promote(line: str, request: Request):
        return desk.promote(line, str((await body_of(request)).get("to") or ""))

    @app.post("/api/desk/lines/{line}/certify")
    async def api_desk_certify(line: str, request: Request):
        body = await body_of(request)
        return desk.certify(line, str(body.get("reference") or ""), str(body.get("date") or ""))

    @app.post("/api/desk/access-requests")
    async def api_desk_access_request(request: Request):
        body = await body_of(request)
        return desk.request_access(str(body.get("application_id") or ""), str(body.get("product_id") or ""))

    @app.post("/api/desk/grants/{grant_id}/approve")
    def api_desk_approve(grant_id: str):
        return desk.approve(grant_id)

    @app.post("/api/desk/grants")
    async def api_desk_grant(request: Request):
        return desk.grant(await body_of(request))

    @app.post("/api/desk/principals/{principal_id}/suspend")
    async def api_desk_suspend(principal_id: str, request: Request):
        return desk.suspend(principal_id, (await body_of(request)).get("reason"))

    @app.post("/api/desk/principals/{principal_id}/restore")
    async def api_desk_restore(principal_id: str, request: Request):
        return desk.restore(principal_id, (await body_of(request)).get("reason"))

    @app.post("/api/desk/principals")
    async def api_desk_register(request: Request):
        return desk.register(await body_of(request))

    @app.post("/api/desk/principals/{principal_id}/rotate")
    async def api_desk_rotate(principal_id: str, request: Request):
        body = await body_of(request)
        return desk.rotate(principal_id, str(body.get("mode") or "routine"), body.get("grace_s"))

    @app.post("/api/desk/principals/{principal_id}/remove")
    def api_desk_remove_principal(principal_id: str):
        return desk.remove_principal(principal_id)

    @app.post("/api/desk/principals/{principal_id}/policy")
    async def api_desk_policy(principal_id: str, request: Request):
        return desk.set_policy(principal_id, await body_of(request))

    @app.post("/api/desk/partner-orders")
    async def api_desk_partner_order(request: Request):
        """The application's partner orders a product for it (TMF931), simulated from its workspace."""
        body = await body_of(request)
        application_id, product_id = str(body.get("application_id") or ""), str(body.get("product_id") or "")
        db = get_db()
        app_doc = db["buyers"].find_one({"buyer_id": application_id, "kind": "application"}, {"_id": 0, "partner_id": 1})
        partner = db["buyers"].find_one({"buyer_id": (app_doc or {}).get("partner_id"), "kind": "partner"}, {"_id": 0}) if app_doc else None
        if partner is None:
            return {"ok": False, "reason": f"{application_id} isn't routed through a partner: it has no one to order for it."}
        return desk.partner_order(partner, application_id, product_id)

    @app.get("/api/dlq/entry")
    def api_dlq_entry(id: str):
        r = data.dlq_entry(get_db(), id)
        if r is None:
            raise HTTPException(404, f"no dead-letter entry {id}")
        return r

    @app.get("/api/doc")
    def api_doc(collection: str, key: str):
        """The live document behind a region, for the data-model popup (allow-listed collections only)."""
        d = documents.document(get_db(), collection, key)
        if d is None:
            raise HTTPException(404, f"no {collection} document for {key}")
        return d

    @app.post("/api/product-call")
    def api_product_call(application_id: str = Query(..., alias="app"), env: str = "sandbox", product: str | None = None,
                         subscriber: str = "sub-000001", operation: str = "check", max_age: str | None = Query(None, alias="maxAge"),
                         location: str | None = None):
        """The selected application calls the selected product through the answer service (which writes the receipt).
        Returns the request as sent, the response with extension fields marked, and the receipt's trace, read back."""
        db = get_db()
        r = caller.call(db, application_id, env, product, operation, subscriber, max_age, location)
        if r.get("ok"):
            r["response_lines"] = studio.json_lines(r["response"], set(r["response_extension_keys"]))
            r["receipt"] = workspace.trace(db, r["receipt_id"]) if r.get("receipt_id") else None
        return r

    @app.post("/api/action-call")
    def api_action_call(application_id: str = Query(..., alias="app"), env: str = "sandbox", step: str = "list-profiles",
                        site: str | None = None, till: str | None = None, profile: str | None = None, duration: str | None = None,
                        session: str | None = None):
        """Scenario 7: one step of the action path, called as the presenter acting for Alpenmarkt's application. Returns
        the request as sent, the response and the receipt's trace, read back (the answer service wrote it)."""
        db = get_db()
        r = actor.call(db, application_id, env, step, site, till, profile, duration, session)
        if r.get("ok"):
            r["response_lines"] = studio.json_lines(r["response"], set()) if r["response"] else []
            r["receipt"] = workspace.trace(db, r["receipt_id"]) if r.get("receipt_id") else None
        return r

    @app.post("/api/scenarios/{n}/run")
    def api_run_scenario(n: int, application_id: str = Query(..., alias="app"), env: str = "sandbox", subscriber: str = "sub-000001"):
        return scenario_result(n, application_id, env, subscriber)

    @app.post("/api/estate/{lever}/run")
    def api_run_lever(lever: str, application_id: str = Query(..., alias="app"), env: str = "sandbox", subscriber: str = "sub-000001"):
        return {**levers.run(lever, application_id, env, subscriber), "feeds": feeds.status()}

    @app.get("/api/app/{application_id}/fan-out")
    def api_fan_out(application_id: str, env: str = Query("sandbox", pattern="^(sandbox|preproduction|production)$")):
        """The Sandbox's fan-out region polls this: the last event delivered to the application, every delivery it caused."""
        return {"fan_out": deliveries.fan_out(get_db(), application_id, env)}

    @app.get("/api/partner-callback")
    def api_partner_callback():
        return partner.state()

    @app.post("/api/partner-callback/{mode}")
    def api_partner_callback_set(mode: str, application_id: str = Query(..., alias="app"), env: str = "sandbox"):
        return partner.set(mode, application_id, env)

    @app.get("/api/feeds")
    def api_feeds():
        return {"feeds": feeds.status(), "refusal": feeds.refusal()}

    @app.post("/api/feeds/{feed}/{action}")
    def api_feed_lever(feed: str, action: str):
        if action not in ("pause", "resume"):
            raise HTTPException(404, f"no action {action}")
        if hosted():
            raise HTTPException(409, HOSTED_REFUSAL)  # the pod has no mongosh; see feeds.hosted()
        return feeds.pause(feed) if action == "pause" else feeds.resume(feed)

    @app.get("/api/maintenance")
    def api_maintenance():
        return maintenance.status(get_db()) if hosted() else {"hosted": False}

    @app.post("/api/maintenance/clear")
    async def api_maintenance_clear(request: Request):
        if not hosted():
            raise HTTPException(404, "the clear runs in the hosted demo")
        if not request.headers.get("content-type", "").lower().startswith("application/json"):
            raise HTTPException(415, "the clear takes a JSON body")  # a cross-site form can't send one
        try:
            body = await request.json()
        except ValueError:
            body = None
        if not isinstance(body, dict) or body.get("confirm") is not True:
            raise HTTPException(400, 'send {"confirm": true}')
        code, out = await run_in_threadpool(maintenance.request_clear, get_db())
        return JSONResponse(out, status_code=code)

    @app.get("/api/exceptions")
    def api_exceptions():
        return exceptions.exceptions(get_db())

    @app.get("/api/lag")
    def api_lag(range: str = RangeKey):
        return data.lag(get_db(), range)

    @app.get("/api/dlq")
    def api_dlq():
        return data.dlq(get_db())

    @app.get("/api/narrative")
    def api_narrative():
        return data.narrative(get_db())

    @app.get("/api/status")
    def api_status():
        return {**data.status(get_db()), "answer_service": answer_status(), "feeds": feeds.status()}

    return app


async def body_of(request: Request) -> dict:
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(400, "the request body isn't JSON") from None
    if not isinstance(body, dict):
        raise HTTPException(400, "the request body is a JSON object")
    return body


def readonly_db():
    from pymongo import MongoClient

    client = MongoClient(os.environ["MONGODB_URI_READONLY"], tz_aware=True, appname="agent-gateway-demo/console")
    db = client[os.environ.get("MONGODB_DB", "gateway")]
    return lambda: db
