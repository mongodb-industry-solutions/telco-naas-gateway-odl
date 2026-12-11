"""Site connectivity, the first action product: a partner orders an enterprise site's connectivity with
targets, the gateway governs the order, the fulfilment layer decides and activates it, and every step is a receipt.

  POST   /p/{product_id}/site-connectivity/v0/site-orders                  createSiteOrder   (201: ACTIVE or NOT_FEASIBLE)
  GET    /p/{product_id}/site-connectivity/v0/site-orders                  listSiteOrders
  GET    /p/{product_id}/site-connectivity/v0/site-orders/{siteOrderId}    getSiteOrder
  DELETE /p/{product_id}/site-connectivity/v0/site-orders/{siteOrderId}    cancelSiteOrder   (200: CANCELLED)

The contract is authored (contracts/gateway/site-connectivity/v0/). The same four operations are MCP tools
(services/answer/mcp_endpoint.py). Deterministic, no model on the path. In order, for an order:

  0 published      as for an answer: an unknown or unpublished product is the gateway's unreceipted 404
  1 caller         the token, its environment and purpose                                     401 unreceipted · 403
  2 validate       against the authored contract                                              400 INVALID_ARGUMENT
  3 entitlement    status × environment: the grant, then the principal's allow-list   403 PERMISSION_DENIED
  4 the site       one of the partner's own registered sites (its organisation's)               404 NOT_FOUND, DENY [ENTITLEMENT]
  5 quota          the principal's brake, the grant's window                                  429
  6 the order      one active order per site and environment (a unique index)                 409 ALREADY_EXISTS
  7 capacity       the area's budget, one atomic conditional increment, BEFORE the layer is asked   409 CAPACITY_EXHAUSTED
  8 the layer      submit → feasibility → plan → activation; the layer decides
                   not feasible → the order is closed (NOT_FEASIBLE) and its capacity returned; the layer didn't
                   answer → FAILED, capacity returned, 503 UNAVAILABLE (transport; never an authorization denial)
  9 receipt        kind: action, once, at the order's end state; the order document then links it

**A declared outcome on the wire, the layer's words on the receipt.** The layer's reasons name its inventory (an
access node, a CPE), so they are kept verbatim on the receipt (`result.fulfilment.reasons`) and never leave: the partner
is given `state` and, when not feasible, `unmetTargets`, which are its own target names. Each wire property leaves only
if its registry field is in the product's `fields` (the allow-list).

Capacity: `capacity_budgets` holds `budget` and `committed` per area. The increment's filter is `committed < budget`,
so `committed` never exceeds `budget`, concurrent orders included; an order that ends or fails returns its unit once
(the cancel's transition `ACTIVE → CANCELLED` is conditional, so two cancellations release one). The layer never sees an
order the budget refused.

Cancelling asks the layer first (its cancel is idempotent) and ends the order only if it answered: a layer that can't be
reached leaves the order ACTIVE, the unit held, and says so (503), rather than guess. A layer that answers 404 (it holds no
such intent: it was restarted, or lost it) has nothing left to end, so the order ends here, the reason kept on the receipt
(`INTENT_NOT_FOUND`); otherwise an order whose intent the layer lost could never be cancelled.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from functools import cache

import yaml
from pymongo.errors import DuplicateKeyError

from services.answer import auth, contract
from services.answer.adapters import fulfilment as layer
from services.answer.adapters.fiber_availability import SourceResult, iso
from services.answer.app import Answer, AnswerService, entitlement_note, rating, request_hash, take_brake, take_quota
from services.governance import entitlement as entitlements
from sim.envelope import ENVIRONMENTS
from sim.kafka import REPO_ROOT

PRODUCT_API = "site-connectivity"
ORDERS, SITES, BUDGETS = "site_orders", "sites", "capacity_budgets"
DEPENDENCY = "fulfilment-layer"
SPEC_PATH = REPO_ROOT / "contracts" / "gateway" / "site-connectivity" / "v0" / "site-connectivity.yaml"
BASE = "/site-connectivity/v0"
HOLDING = ("PENDING", "ACTIVE")  # the states that hold a site (and, once taken, its unit of capacity)
# registry fields that let a layer-derived wire property leave (products.fields is the allow-list)
WIRE = {"state": "LV:site_order.state", "targets": "LV:site_order.targets", "unmetTargets": "LV:site_order.unmet_targets",
        "activatedAt": "LV:site_order.activated_at"}
TARGET_WIRE = {"pos_latency_ms": "posLatencyMs", "availability_pct": "availabilityPct", "segmentation": "segmentation",
               "kiosk_count": "kioskCount", "services": "services"}
OPERATIONS = (
    {"op": "create-site-order", "asks": "Order a site's connectivity with targets.", "request": "CreateSiteOrder", "read_only": False},
    {"op": "list-site-orders", "asks": "List the application's own site orders.", "request": None, "read_only": True},
    {"op": "get-site-order", "asks": "Read one of the application's own site orders.", "request": "SiteOrderRef", "read_only": True},
    {"op": "cancel-site-order", "asks": "End an active site order and release its capacity.", "request": "SiteOrderRef", "read_only": False},
)
REF_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["siteOrderId"],
              "properties": {"siteOrderId": {"type": "string", "pattern": "^so-[0-9a-f]{20}$"}}}


@cache
def spec() -> contract.Spec:
    return contract.Spec(yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8")))


def stored_targets(wire: dict) -> dict:
    """The contract's camel-case targets as the order document keeps them."""
    inverse = {v: k for k, v in TARGET_WIRE.items()}
    return {inverse[k]: v for k, v in wire.items()}


def wire_targets(stored: dict) -> dict:
    return {TARGET_WIRE[k]: v for k, v in stored.items() if k in TARGET_WIRE}


def is_site_connectivity(product: dict | None) -> bool:
    return bool(product) and product.get("operator_api") == PRODUCT_API


def input_schema(op: dict) -> dict:
    """An MCP tool's input schema: the authored contract's request schema, or the order reference."""
    if op["request"] is None:
        return {"type": "object", "additionalProperties": False, "properties": {}}
    if op["request"] == "SiteOrderRef":
        return REF_SCHEMA
    return contract.json_schema(spec().doc, {"$ref": f"#/components/schemas/{op['request']}"})


class Ctx:
    """One call's identity and receipt, up to the decision."""

    def __init__(self, product: dict, caller: auth.Caller, headers: dict, receipt: dict, now: datetime, correlator: str | None,
                 correlation: str, out_headers: dict, objective: int | None, event: str | None):
        self.product, self.caller, self.headers, self.receipt, self.now, self.event = product, caller, headers, receipt, now, event
        self.correlator, self.correlation, self.out_headers = correlator, correlation, out_headers
        self.application, self.environment = caller.application, receipt["environment"]
        self.grant: dict | None = None
        self.obj = {"objective_ms": int(objective)} if objective is not None else {}
        # nothing read from the layer yet: an unknown age can't be vouched for (as for request-time receipts)
        self.readiness = {"state": "OBJECTIVE_BREACHED", **self.obj,
                          "dependencies": {DEPENDENCY: {"role": "facts", "state": "unknown", **self.obj}}}
        self.source: dict | None = None
        self.fulfilment: dict | None = None


class SiteOrders:
    def __init__(self, service: AnswerService, client: layer.FulfilmentClient | None = None):
        self.service, self.db = service, service.db
        self.client = client or layer.FulfilmentClient()

    def ensure_indexes(self) -> None:
        o = self.db[ORDERS]
        o.create_index("site_order_id", unique=True, name="site_order_id_unique")
        # one order holds a site at a time, atomically: a second concurrent order for it can't be inserted
        o.create_index([("site_ref", 1), ("environment", 1)], unique=True, name="site_environment_holding",
                       partialFilterExpression={"state": {"$in": list(HOLDING)}})
        o.create_index([("application_id", 1), ("environment", 1), ("created_at", -1)], name="application_environment_created")

    # ----- the doors -----------------------------------------------------------------------------------------------

    def create(self, product_id: str, body, headers: dict, interface: str = "rest", tool: str | None = None) -> tuple[int, object, dict]:
        ctx = self.begin(product_id, headers, "action", interface, tool, "SITE_ORDER")
        if not isinstance(ctx, Ctx):
            return ctx
        order = None
        try:
            self.admit(ctx)
            if not isinstance(body, dict) or not spec().complies(body, "CreateSiteOrder"):
                raise Answer(400, "INVALID_ARGUMENT", ("SCHEMA",))
            self.entitle(ctx)
            site = self.db[SITES].find_one({"site_ref": body["siteRef"], "organisation_id": ctx.application.get("organisation_id"),
                                            "status": "active"}, {"_id": 0})
            if site is None:  # unknown, closed or another organisation's: the same 404, so existence isn't disclosed
                raise Answer(404, "NOT_FOUND", ("ENTITLEMENT",))
            self.quota(ctx)
            order = self.new_order(ctx, site, body)
            if not self.take_capacity(order):
                self.db[ORDERS].update_one({"site_order_id": order["site_order_id"]},
                                           {"$set": {"state": "REFUSED", "refused_reason": "CAPACITY"}})
                raise Answer(409, "CAPACITY_EXHAUSTED", ("CAPACITY",))  # the layer is never asked
            return self.fulfil(ctx, order, site, body)
        except Answer as a:
            return self.finish(ctx, order, None, a, body)

    def cancel(self, product_id: str, order_id: str, headers: dict, interface: str = "rest", tool: str | None = None):
        ctx = self.begin(product_id, headers, "action", interface, tool, "SITE_CANCEL")
        if not isinstance(ctx, Ctx):
            return ctx
        ctx.receipt["site_order_id"] = order_id
        order = None
        try:
            self.admit(ctx)
            self.entitle(ctx)
            self.quota(ctx)
            order = self.db[ORDERS].find_one({"site_order_id": order_id, "application_id": ctx.receipt["application_id"],
                                              "environment": ctx.environment}, {"_id": 0})
            if order is None:
                raise Answer(404, "NOT_FOUND")
            if order["state"] != "ACTIVE":
                raise Answer(409, "CONFLICT")
            self.service.sessions.end_for_site(ctx, order)  # its sessions end first, each receipted
            intent = (order.get("fulfilment") or {}).get("intent_ref")
            result = self.client.cancellation(intent, "ended by the buyer", ctx.receipt["request_id"])
            ctx.source = self.source_of([("cancellation", result)])
            gone = result.state == "RESPONDED" and result.http_status == 404  # the layer holds no such intent: nothing left to end there
            if not gone and (result.state != "RESPONDED" or result.http_status != 200 or result.body.get("state") != "cancelled"):
                raise Answer(503, "UNAVAILABLE")  # the layer didn't vouch for the end: the order stays ACTIVE, its unit held
            ctx.readiness = self.current(ctx, None)  # the layer answered now: fresh, with no as-of of ours (it gave none)
            ctx.fulfilment = {**order["fulfilment"], "state": "cancelled", "reasons": [{
                "code": "INTENT_NOT_FOUND", "target": intent or "intent",
                "detail": "The layer holds no such intent (it was restarted, or lost it): nothing was left to end there; the order is ended here."}] if gone else []}
            mine = self.db[ORDERS].update_one({"site_order_id": order_id, "state": "ACTIVE"},
                                              {"$set": {"state": "CANCELLED", "budget_held": False, "cancelled_at": ctx.now,
                                                        "fulfilment": ctx.fulfilment}})
            if mine.matched_count != 1:  # another cancellation ended it first: it released the unit
                raise Answer(409, "CONFLICT")
            self.release(order)
            order = {**order, "state": "CANCELLED", "budget_held": False, "cancelled_at": ctx.now, "fulfilment": ctx.fulfilment}
            return self.finish(ctx, order, "CANCELLED", None, None)
        except Answer as a:
            return self.finish(ctx, order, None, a, None)

    def get(self, product_id: str, order_id: str | None, headers: dict, interface: str = "rest", tool: str | None = None):
        """One order, or (order_id None) the application's own list, newest first. An invocation receipt either way."""
        ctx = self.begin(product_id, headers, "invocation", interface, tool, None)
        if not isinstance(ctx, Ctx):
            return ctx
        try:
            self.admit(ctx)
            self.entitle(ctx)
            take_brake(self.db, ctx.caller, ctx.now, True)
            flt = {"application_id": ctx.receipt["application_id"], "environment": ctx.environment}
            if order_id is not None:
                found = self.db[ORDERS].find_one({**flt, "site_order_id": order_id}, {"_id": 0})
                if found is None:
                    raise Answer(404, "NOT_FOUND")
                orders = [found]
            else:
                orders = sorted(self.db[ORDERS].find(flt, {"_id": 0}), key=lambda o: o["created_at"], reverse=True)
        except Answer as a:
            return self.finish(ctx, None, None, a, None)
        rid = ctx.receipt["receipt_id"]
        body = [self.wire(ctx.product, o, rid) for o in orders] if order_id is None else self.wire(ctx.product, orders[0], rid)
        ctx.readiness = {"state": "FRESH", **ctx.obj, "dependencies": {}}  # the gateway's own record: no feed read
        ctx.receipt.update({"coverage": "operator-defined: the order's declared fields", "authorization": {"decision": "PERMIT", "reasons": []},
                            "readiness": ctx.readiness, "sources_read": [],
                            "result": {"state": "EXECUTED", "answer_snapshot": body},
                            "transport": self.transport(ctx, 200, None, None),
                            "rating": rating(ctx.product, ctx.grant, ctx.environment, "PERMIT", "EXECUTED", ctx.application.get("cost_centre")),
                            "request_hash": request_hash({"siteOrderId": order_id} if order_id else {}, None)})
        self.service.store(ctx.receipt)
        return 200, body, {**ctx.out_headers, "X-Receipt-Id": rid}

    # ----- the steps -----------------------------------------------------------------------------------------------

    def begin(self, product_id: str, headers: dict, kind: str, interface: str, tool: str | None, event: str | None,
              serves=is_site_connectivity, new_id: str | None = "site_order_id"):
        """The call's context, or the gateway's own unreceipted answer (an unknown product, no valid token). `serves`
        says which products the caller's API is (QoD sessions share this setup); `new_id` the receipt's own id field."""
        svc, now = self.service, self.service.clock()
        correlator = headers.get("x-correlator")
        out = {"x-correlator": correlator} if correlator is not None else {}
        product = self.db["products"].find_one({"product_id": product_id}, {"_id": 0})
        if not serves(product):
            return svc.error(Answer(404, "NOT_FOUND", receipted=False), out)
        try:
            caller = auth.identify(self.db, headers, now, svc.ring)
        except auth.Unauthenticated:
            return svc.error(Answer(401, "UNAUTHENTICATED", receipted=False), {**out, **auth.challenge()})
        environment = auth.requested_environment(caller, headers)
        if environment not in ENVIRONMENTS:
            return svc.error(Answer(401, "UNAUTHENTICATED", receipted=False), {**out, **auth.challenge()})
        app_id = caller.application_id
        if not entitlements.published(product, app_id):
            return svc.error(Answer(404, "NOT_FOUND", receipted=False), out)
        receipt_id, request_id = f"rcpt-{uuid.uuid4().hex[:20]}", f"req-{uuid.uuid4().hex[:20]}"
        correlation = correlator if correlator and contract.correlator_pattern().match(correlator) else f"corr-{uuid.uuid4().hex[:16]}"
        application = caller.application
        receipt = {
            "receipt_id": receipt_id, "kind": kind, "ts": now, "environment": environment, "request_id": request_id,
            "organisation_id": application.get("organisation_id"), "partner_id": application.get("partner_id"),
            "application_id": app_id, **auth.receipt_fields(caller, headers, interface, tool),
            "route": application.get("route"), "attribution_basis": application.get("attribution_basis"),
            "product_id": product_id, "product_name": product.get("name"), "product_line": product.get("product_line"),
            "api_version": product["api_version"], "release_id": (product.get("release") or {}).get("release_id"),
            "contract_mode": product.get("contract_mode"), "tier_delivered": product.get("tier"), "purpose": product.get("purpose"),
            "legal_basis": product["legal_basis_required"], "sources_read": [DEPENDENCY], "outcome_ref": None,
        }
        if kind == "action" and new_id:
            receipt[new_id] = f"so-{uuid.uuid4().hex[:20]}"
        dep = next(iter(self.db["source_dependencies"].find({"dependency_id": DEPENDENCY}, {"_id": 0})), {})
        return Ctx(product, caller, headers, receipt, now, correlator, correlation, out, dep.get("objective_watermark_age_ms"), event)

    def admit(self, ctx: Ctx) -> None:
        if (reason := auth.screen(ctx.caller, ctx.product, ctx.headers)) is not None:  # the screen's order: environment, purpose
            raise Answer(403, "PERMISSION_DENIED", (reason,))
        if ctx.correlator is not None and not contract.correlator_pattern().match(ctx.correlator):
            raise Answer(400, "INVALID_ARGUMENT", ("SCHEMA",))

    def entitle(self, ctx: Ctx) -> None:
        ent = entitlements.entitle(self.db, ctx.product, ctx.receipt["application_id"], ctx.environment, ctx.now)
        if ent.grant is None:
            raise Answer(403, "PERMISSION_DENIED", (ent.reason or "ENTITLEMENT",))
        ctx.grant = ent.grant
        ctx.receipt["grant_id"] = ctx.grant["grant_id"]
        ctx.receipt["entitlement"] = entitlement_note(ctx.grant)
        if not auth.in_scope(ctx.caller, ctx.product):  # the principal's allow-list: after the grant, so it only narrows
            raise Answer(403, "PERMISSION_DENIED", ("PRINCIPAL_SCOPE",))

    def quota(self, ctx: Ctx) -> None:
        take_brake(self.db, ctx.caller, ctx.now, True)
        allowed, window_end = take_quota(self.db, ctx.grant, ctx.now)
        if not allowed:
            retry = max(1, int((window_end - ctx.now).total_seconds()))
            raise Answer(429, "QUOTA_EXCEEDED", ("QUOTA",), headers={"Retry-After": str(retry)})

    def new_order(self, ctx: Ctx, site: dict, body: dict) -> dict:
        doc = {"site_order_id": ctx.receipt["site_order_id"], "organisation_id": ctx.application.get("organisation_id"),
               "partner_id": ctx.application.get("partner_id"), "application_id": ctx.receipt["application_id"],
               "product_id": ctx.product["product_id"], "environment": ctx.environment, "site_ref": site["site_ref"],
               "area": site["area"], "targets": stored_targets(body["targets"]), "state": "PENDING", "budget_held": False,
               "created_at": ctx.now, "receipt_ids": []}
        doc = {k: v for k, v in doc.items() if v is not None}
        # one order holds a site at a time: the pre-check says so plainly, the unique index holds it under concurrency
        if self.db[ORDERS].find_one({"site_ref": site["site_ref"], "environment": ctx.environment, "state": {"$in": list(HOLDING)}}):
            raise Answer(409, "ALREADY_EXISTS")
        try:
            self.db[ORDERS].insert_one(dict(doc))
        except DuplicateKeyError:
            raise Answer(409, "ALREADY_EXISTS") from None
        return doc

    def take_capacity(self, order: dict) -> bool:
        """One atomic conditional increment: it matches only while committed < budget, so it can't overshoot."""
        budget_id = f"{order['product_id']}:{order['area']}"
        taken = self.db[BUDGETS].find_one_and_update({"budget_id": budget_id, "$expr": {"$lt": ["$committed", "$budget"]}},
                                                     {"$inc": {"committed": 1}})
        if taken is not None:
            order["budget_held"] = True
            self.db[ORDERS].update_one({"site_order_id": order["site_order_id"]}, {"$set": {"budget_held": True}})
        return taken is not None

    def release(self, order: dict) -> None:
        self.db[BUDGETS].update_one({"budget_id": f"{order['product_id']}:{order['area']}", "committed": {"$gt": 0}},
                                    {"$inc": {"committed": -1}})

    @staticmethod
    def source_of(steps: list[tuple[str, SourceResult]]) -> dict:
        """The receipt's transport.source for several calls: the last one's state and status, every call counted, the
        time summed."""
        last = steps[-1][1]
        out = {"dependency_id": DEPENDENCY, "state": last.state, "http_status": last.http_status,
               "latency_ms": sum(r.latency_ms for _, r in steps), "attempts": sum(r.attempts for _, r in steps)}
        if last.error:
            out["error"] = last.error[:300]
        return out

    def fulfil(self, ctx: Ctx, order: dict, site: dict, body: dict) -> tuple[int, object, dict]:
        """Ask the layer, step by step. It decides; the gateway records its answer verbatim."""
        trace, steps, held = ctx.receipt["request_id"], [], {"layer": layer.layer_name()}
        ctx.fulfilment = held

        def step(name: str, result: SourceResult, ok: int) -> dict:
            steps.append((name, result))
            ctx.source = self.source_of(steps)
            if result.state != "RESPONDED" or result.http_status != ok:
                self.abandon(order, held, trace)
                raise Answer(503, "UNAVAILABLE")  # transport: the layer didn't answer, or answered off its contract
            return result.body

        intent = step("submit", self.client.submit(layer.intent_request(site["name"], order["targets"], order["site_order_id"]), trace), 201)
        held.update(intent_ref=intent["intentId"], state=intent["state"])
        check = step("feasibility", self.client.feasibility(intent["intentId"], trace), 200)
        held.update(state=check["state"])
        if not check["feasible"]:  # decided: the order closes, its unit returns, and the layer's intent is closed too
            held["reasons"] = check["reasons"]
            self.client.cancellation(intent["intentId"], "not feasible: closed by the gateway", trace)  # best effort
            self.close(order, "NOT_FEASIBLE", held)
            ctx.readiness = self.current(ctx, check.get("checkedAt"))
            return self.finish(ctx, order, "NOT_FEASIBLE", None, body)
        plan = step("plan", self.client.plan(intent["intentId"], trace), 200)
        held.update(state="planned", plan_ref=plan["planRef"])
        active = step("activation", self.client.activation(intent["intentId"], trace), 200)
        if active.get("state") != "active":
            self.abandon(order, held, trace)
            raise Answer(503, "UNAVAILABLE")
        held.update(state="active", reasons=[])
        order.update(state="ACTIVE", activated_at=ctx.now, fulfilment=held)
        self.db[ORDERS].update_one({"site_order_id": order["site_order_id"]},
                                   {"$set": {"state": "ACTIVE", "activated_at": ctx.now, "fulfilment": held}})
        ctx.readiness = self.current(ctx, active.get("activatedAt"))
        return self.finish(ctx, order, "ACTIVE", None, body)

    def abandon(self, order: dict, held: dict, trace: str) -> None:
        """The layer failed mid-order: close the intent it may hold (best effort, no retry), end the order, return the unit."""
        if held.get("intent_ref"):
            self.client.cancellation(held["intent_ref"], "the gateway abandoned the order", trace)
        self.close(order, "FAILED", held)

    def close(self, order: dict, state: str, held: dict) -> None:
        """An order that ends without being active: its state and the layer's answer recorded, its unit returned once."""
        was = order.get("budget_held")
        order.update(state=state, fulfilment=held)
        self.db[ORDERS].update_one({"site_order_id": order["site_order_id"]},
                                   {"$set": {"state": state, "budget_held": False, "fulfilment": held}})
        order["budget_held"] = False
        if was:
            self.release(order)

    @staticmethod
    def current(ctx: Ctx, at: str | None) -> dict:
        """The layer answered now: its own as-of is what it said, when it said one (never one of ours)."""
        out = {"state": "FRESH", **ctx.obj, "dependencies": {DEPENDENCY: {"role": "facts", "state": "current", **ctx.obj}}}
        if at:
            moment = datetime.fromisoformat(at.replace("Z", "+00:00"))
            out["as_of"] = {"site_orders": moment}
            ctx.receipt["facts_as_of"] = {"site_orders": moment}
        return out

    # ----- the end of a call ---------------------------------------------------------------------------------------

    def transport(self, ctx: Ctx, status: int, code: str | None, source: dict | None) -> dict:
        timeout = (source or {}).get("state") == "TIMEOUT"
        return {"state": "TIMEOUT" if timeout else "RESPONDED", "http_status": status, "error_code": code,
                "correlation_id": ctx.correlation, "attempt": 1, **({"source": source} if source else {})}

    def wire(self, product: dict, order: dict, receipt_id: str) -> dict:
        """The order as the buyer sees it: its own identity always, each other property only if its field is allowed."""
        allowed = set(product.get("fields") or [])
        out = {"siteOrderId": order["site_order_id"], "siteRef": order["site_ref"], "createdAt": iso(order["created_at"]),
               "receiptRef": receipt_id}
        if WIRE["state"] in allowed:
            out["state"] = order["state"]
        if WIRE["targets"] in allowed:
            out["targets"] = wire_targets(order["targets"])
        if WIRE["unmetTargets"] in allowed and order["state"] == "NOT_FEASIBLE":
            out["unmetTargets"] = layer.unmet_targets((order.get("fulfilment") or {}).get("reasons") or [])
        if WIRE["activatedAt"] in allowed and order.get("activated_at"):
            out["activatedAt"] = iso(order["activated_at"])
        return out

    def finish(self, ctx: Ctx, order: dict | None, outcome: str | None, refusal: Answer | None, body) -> tuple[int, object, dict]:
        """The receipt, once, and the response. `outcome` is an order's declared end state when the call succeeded
        (ACTIVE, NOT_FEASIBLE, CANCELLED); `refusal` a non-2xx outcome. `order` links the receipt to its order."""
        receipt, kind = ctx.receipt, ctx.receipt["kind"]
        headers = {**ctx.out_headers, "X-Receipt-Id": receipt["receipt_id"], **(refusal.headers if refusal else {})}
        if refusal is None:
            status = 201 if ctx.event == "SITE_ORDER" else 200
            payload = self.wire(ctx.product, order, receipt["receipt_id"]) if kind == "action" else None
        else:
            status, payload = refusal.status, {"status": refusal.status, "code": refusal.code, "message": refusal.message}
        decision = "DENY" if refusal and refusal.reasons else "PERMIT"
        executed = refusal is None and outcome in ("ACTIVE", "CANCELLED")
        if kind == "action":  # the declared outcome: the order's end state, else why the call didn't reach one
            receipt["action"] = {"event": ctx.event, "outcome": outcome or ("FAILED" if refusal.status == 503 else "REFUSED")}
        result = {"state": "EXECUTED" if executed else "NOT_EXECUTED"}
        if kind == "action" and order is not None:
            if executed:
                result["promised"] = order["targets"]
            if ctx.fulfilment:
                result["fulfilment"] = {k: v for k, v in ctx.fulfilment.items() if v is not None}
        receipt.update({
            "coverage": "operator-defined: the order's declared fields" if executed else "none",
            "authorization": {"decision": decision, "reasons": list(refusal.reasons) if refusal else []},
            "readiness": ctx.readiness, "result": result,
            "transport": self.transport(ctx, status, refusal.code if refusal else None, ctx.source),
            "rating": rating(ctx.product, ctx.grant, ctx.environment, decision, "EXECUTED" if executed else "NOT_EXECUTED",
                             ctx.application.get("cost_centre")),
            "request_hash": request_hash(body if isinstance(body, dict) else {}, None),
        })
        self.service.store(receipt)
        if order is not None and kind == "action":
            self.db[ORDERS].update_one({"site_order_id": order["site_order_id"]}, {"$push": {"receipt_ids": receipt["receipt_id"]}})
        return status, payload, headers
