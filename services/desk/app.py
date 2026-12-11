"""The desk's HTTP surface: the Studio's writes, called by the console's one confined module
(services/dashboard/desk.py).

Operator-internal, with no authentication in the demo (in a deployment it would sit behind the ingress's SSO;
not built). The caller names itself in `X-Actor` ("operator (console)" for the Studio); the desk records it on every
product_events entry. Routes are verbs on product lines, chosen so that the console's no-write guard
(a test bans the database's own command words) stays strict: compose, edit, remove.

  GET  /health                         the desk's session and database
  POST /lines                          compose a draft line from an adapter
  POST /lines/{line}/edit/{step}       product · sources · contract · policy
  POST /lines/{line}/remove            any line composed here, with its cascade (grants, subscriptions, quota windows;
                                       never receipts); a kept line leaves the kept file too
  POST /lines/{line}/keep              keep the line in the baseline: a snapshot in .demo/products.kept.json
  POST /baseline                       discard what isn't kept, restore the kept lines, reload the seed files
  GET  /session                        this session's lines that aren't kept (the Clear dialog's list)
  POST /lines/{line}/validate          every check, recorded on each tier; draft → validated when all blocking pass
  POST /lines/{line}/promote           {to}: validated → sandbox → certified → live, one step, audited
  POST /lines/{line}/certify           {reference, date}: the GSMA certification, recorded in sandbox
  POST /access-requests                {application_id, product_id}: a pending test-only preproduction grant
  POST /grants/{grant_id}/approve      a pending request made active
  POST /grants                         {application_id, product_id, quota?, rating_profile?}: production access
  POST /principals/{id}/suspend        {reason?}: the kill switch: no token, and DENY [SUSPENDED]
                                       on the next call with any token it holds; a credential event
  POST /principals/{id}/restore        {reason?}: active again; a credential event
  POST /principals/{id}/policy         {allowed_products?, rate_limit?}: the allow-list (product ids or lines; it only
                                       narrows the application's grants) and the per-minute rate limit; a credential event
  POST /principals                     {principal_id, name, application_id, purpose, environments, allowed_products,
                                       rate_limit}: register an agent; its secret goes to its secret store
  POST /principals/{id}/rotate         {mode: routine | compromise, grace_s?}: a new secret to the store; routine keeps
                                       the previous one for the grace window; compromise needs the agent suspended
  POST /principals/{id}/remove         an agent registered at the desk removed (seeded ones refuse); its record stays

The partner's door (services/desk/tmf931.py): TMF931 Open Gateway Onboarding and Ordering v5.2.1, under
/tmf-api/openGatewayOperateAPIOnboardingAndOrdering/v5. The partner names itself in X-Channel-Partner (a simulation
marker; the ingress authenticates it in a deployment); answers and errors are TMF documents.

  POST /apiProductOrder                an order: each item completed (a production grant, origin tmf931:<id>) or rejected
  GET  /apiProductOrder[/{id}]         the partner's orders
  GET  /apiProduct[/{id}]              the partner's inventory: what its orders hold

The partner's usage (services/desk/tmf635.py): TMF635 Product Usage Management v5.0.0, under
/tmf-api/productUsageManagement/v5, read-only, the same partner marker.

  GET  /productUsage[/{id}]            the rated usage of the partner's applications, one record per usage rollup
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from pathlib import Path

from services.desk import catalog, grants, principals, release, session as sessions, tmf635, tmf931
from services.desk.catalog import DeskError

ACTOR = "operator (console)"


def create_app(db, session: str = "dev", clock: Callable[[], datetime] | None = None,
               workspace: Callable[[], dict] | None = None, kept: Path | None = None,
               sink: tmf931.SinkUrl | None = None, post: tmf931.Post | None = None) -> FastAPI:
    """`workspace` returns the processors' state (ops.workspace_processors' shape), read by Validate. `kept` is the
    kept lines' file (default .demo/products.kept.json through the git common directory). `sink` and `post` send a
    partner's order notifications (default: the simulated partner sink at PARTNER_SINK_URL, over HTTP)."""
    kept = kept or sessions.kept_path()
    clock = clock or (lambda: datetime.now(timezone.utc))
    workspace = workspace or (lambda: {"error": "the processors' state is not configured", "processors": {}})
    app = FastAPI(title="Network Gateway desk", docs_url=None, redoc_url=None)

    async def run(request: Request, fn) -> JSONResponse:
        try:
            body = await request.json() if (await request.body()) else {}
        except ValueError:
            return JSONResponse({"ok": False, "reason": "The request body isn't JSON."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"ok": False, "reason": "The request body is a JSON object."}, status_code=400)
        actor = request.headers.get("x-actor") or ACTOR
        try:
            return JSONResponse(fn(body, actor, clock()))
        except DeskError as e:
            return JSONResponse(e.body(), status_code=e.status)

    @app.get("/health")
    def health():
        return {"ok": True, "session": session, "database": getattr(db, "name", None)}

    @app.post("/lines")
    async def compose(request: Request):
        return await run(request, lambda body, actor, now: catalog.compose(db, body, actor, session, now))

    @app.post("/lines/{line}/edit/{step}")
    async def edit(line: str, step: str, request: Request):
        return await run(request, lambda body, actor, now: catalog.edit(db, line, step, body, actor, session, now))

    @app.post("/lines/{line}/remove")
    async def remove(line: str, request: Request):
        return await run(request, lambda body, actor, now: sessions.remove(db, kept, line, actor, session, now))

    @app.post("/lines/{line}/keep")
    async def keep(line: str, request: Request):
        return await run(request, lambda body, actor, now: sessions.keep(db, kept, [line], actor, session, now))

    @app.post("/baseline")
    async def baseline(request: Request):
        return await run(request, lambda body, actor, now: sessions.baseline(db, kept, actor, session, now))

    @app.get("/session")
    def this_session():
        return {"session": session, "lines": sessions.list_lines(db, kept, session=session)}

    @app.post("/lines/{line}/validate")
    async def validate(line: str, request: Request):
        return await run(request, lambda body, actor, now: release.validate(db, line, workspace(), actor, session, now))

    @app.post("/lines/{line}/promote")
    async def promote(line: str, request: Request):
        return await run(request, lambda body, actor, now: release.promote(db, line, str(body.get("to") or ""), actor, session, now))

    @app.post("/lines/{line}/certify")
    async def certify(line: str, request: Request):
        return await run(request, lambda body, actor, now: release.certify(db, line, body, actor, session, now))

    @app.post("/access-requests")
    async def access_request(request: Request):
        return await run(request, lambda body, actor, now: grants.request_access(db, body, actor, session, now))

    @app.post("/grants/{grant_id}/approve")
    async def approve(grant_id: str, request: Request):
        return await run(request, lambda body, actor, now: grants.approve(db, grant_id, actor, session, now))

    @app.post("/grants")
    async def grant(request: Request):
        return await run(request, lambda body, actor, now: grants.grant_production(db, body, actor, session, now))

    # -- principals ---------------------------------------------------------------------------
    @app.post("/principals/{principal_id}/suspend")
    async def suspend(principal_id: str, request: Request):
        return await run(request, lambda body, actor, now: principals.suspend(db, principal_id, body, actor, session, now))

    @app.post("/principals/{principal_id}/restore")
    async def restore(principal_id: str, request: Request):
        return await run(request, lambda body, actor, now: principals.restore(db, principal_id, body, actor, session, now))

    @app.post("/principals")
    async def register(request: Request):
        return await run(request, lambda body, actor, now: principals.register(db, body, actor, session, now))

    @app.post("/principals/{principal_id}/rotate")
    async def rotate(principal_id: str, request: Request):
        return await run(request, lambda body, actor, now: principals.rotate(db, principal_id, body, actor, session, now))

    @app.post("/principals/{principal_id}/remove")
    async def remove_principal(principal_id: str, request: Request):
        return await run(request, lambda body, actor, now: principals.remove(db, principal_id, body, actor, session, now))

    @app.post("/principals/{principal_id}/policy")
    async def policy(principal_id: str, request: Request):
        return await run(request, lambda body, actor, now: principals.set_policy(db, principal_id, body, actor, session, now))

    # -- the partner's door: TMF931 ----------------------------------------------------------------------
    def tmf(request: Request, fn, status: int = 200) -> JSONResponse:
        try:
            out = fn(request.headers.get(tmf931.PARTNER_HEADER))
        except tmf931.TmfError as e:
            return JSONResponse(e.body(), status_code=e.status)
        headers = {"X-Total-Count": str(len(out)), "X-Result-Count": str(len(out))} if isinstance(out, list) else None
        return JSONResponse(out, status_code=status, headers=headers)

    @app.post(f"{tmf931.BASE}/apiProductOrder")
    async def tmf_order(request: Request):
        try:
            body = await request.json()
        except ValueError:
            return JSONResponse(tmf931.TmfError(400, "The request body isn't JSON.").body(), status_code=400)
        actor = request.headers.get("x-actor") or ""
        return tmf(request, lambda partner: tmf931.place(db, body, partner, actor, session, clock(), sink, post)[0], 201)

    @app.get(f"{tmf931.BASE}/apiProductOrder")
    def tmf_orders(request: Request):
        return tmf(request, lambda partner: tmf931.orders(db, partner))

    @app.get(f"{tmf931.BASE}/apiProductOrder/{{order_id}}")
    def tmf_order_one(order_id: str, request: Request):
        return tmf(request, lambda partner: tmf931.order(db, partner, order_id))

    @app.get(f"{tmf931.BASE}/apiProduct")
    def tmf_inventory(request: Request):
        return tmf(request, lambda partner: tmf931.inventory(db, partner))

    @app.get(f"{tmf931.BASE}/apiProduct/{{product_id}}")
    def tmf_inventory_one(product_id: str, request: Request):
        def one(partner):
            found = tmf931.inventory(db, partner, product_id)
            if not found:
                raise tmf931.TmfError(404, f"No ApiProduct {product_id} in this partner's inventory.")
            return found[0]
        return tmf(request, one)

    # -- the partner's usage: TMF635, read-only -------------------------------------------------------
    @app.get(tmf635.USAGE)
    def tmf_usage(request: Request):
        try:
            rows, total = tmf635.usage(db, request.headers.get(tmf931.PARTNER_HEADER), dict(request.query_params))
        except tmf931.TmfError as e:
            return JSONResponse(e.body(), status_code=e.status)
        return JSONResponse(rows, headers={"X-Total-Count": str(total), "X-Result-Count": str(len(rows))})

    @app.get(f"{tmf635.USAGE}/{{usage_id}}")
    def tmf_usage_one(usage_id: str, request: Request):
        return tmf(request, lambda partner: tmf635.one(db, partner, usage_id))

    return app
