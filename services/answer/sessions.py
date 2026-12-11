"""Quality on Demand sessions and QoS Profiles: one terminal at the
partner's own active site is given a QoS profile for a duration; the gateway governs the request, the fulfilment layer
decides and grants the duration, and every step is a receipt.

  POST   /p/{product_id}/quality-on-demand/v1/sessions                  createSession       (201: AVAILABLE, or UNAVAILABLE)
  GET    /p/{product_id}/quality-on-demand/v1/sessions/{sessionId}      getSession
  DELETE /p/{product_id}/quality-on-demand/v1/sessions/{sessionId}      deleteSession       (204)
  POST   /p/{product_id}/quality-on-demand/v1/retrieve-sessions         retrieveSessionsByDevice
  POST   /p/{product_id}/qos-profiles/v1/retrieve-qos-profiles          retrieveQoSProfiles
  GET    /p/{product_id}/qos-profiles/v1/qos-profiles/{name}            getQosProfile

The contracts are CAMARA's own, imported and pinned (contracts/camara/quality-on-demand/r3.2/): the gateway serves a
subset of them and says so. Not served: `extend` (a session runs the duration the layer granted), the `sink`
notifications (a request that names one is refused, not ignored), the ports, and every device identifier but the phone
number (UNSUPPORTED_IDENTIFIER). The same operations are MCP tools. Deterministic, no model on the path.

**The device.** A QoD request names its device, 2-legged. The phone number is hashed at the edge and goes no
further: not to the store, not to the layer, not to a receipt. The device must be one the partner registered at one of its
own sites (`sites.devices`), and that site must hold an ACTIVE site order in the environment: the session belongs to that
order, ends with it, and its receipt names it. Anything else is the same `404 IDENTIFIER_NOT_FOUND`, receipted
`DENY [ENTITLEMENT]`, so a number's existence isn't disclosed. The layer is given the partner's own reference for the
terminal and the order's intent, never a number.

In order, for a session: published → caller → validate (400 INVALID_ARGUMENT, 422 MISSING_IDENTIFIER and
UNSUPPORTED_IDENTIFIER) → entitlement → the device at an active site (404) → quota → the profile (the layer's published
list is read; unknown, inactive or deprecated is 422 QOS_PROFILE_NOT_APPLICABLE, before any session is asked of the
layer) → one active session per device and environment (a unique index, 409 CONFLICT) → capacity (the area's budget for
the profile, one atomic conditional increment BEFORE the layer is asked, 409 CAPACITY_EXHAUSTED) → the layer's overlay
(it admits and grants the duration, or rejects: the partner is told UNAVAILABLE and NETWORK_TERMINATED, the layer's reasons
stay on the receipt) → receipt, once, at the end state.

**How a session ends:** the buyer deletes it (the layer is asked to end the overlay and must vouch); the layer's
duration passes (the gateway asks the layer, and ends the session as the layer answers: on the next read, when its budget
is wanted, or when the sweeper's pass finds it due, every 30 s, with nobody reading; services/answer/sweeper.py); or its site order is cancelled (each session ended and receipted before
the order is). Each end is its own receipt and returns the budget's unit once: `end`'s conditional ACTIVE → ENDED makes one whichever of
these asks first, replicas included.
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
from services.answer.app import Answer, AnswerService, entitlement_note, rating, request_hash, take_brake
from services.answer.site_orders import DEPENDENCY, Ctx, SiteOrders
from services.governance import entitlement as entitlements
from sim.identity import msisdn_hash
from sim.kafka import REPO_ROOT

QOD, PROFILES = "quality-on-demand", "qos-profiles"
SESSIONS, RESERVATIONS, ORDERS, SITES, BUDGETS = "sessions", "reservations", "site_orders", "sites", "capacity_budgets"
PIN = REPO_ROOT / "contracts" / "camara" / "quality-on-demand" / "r3.2"
BASE = {QOD: "/quality-on-demand/v1", PROFILES: "/qos-profiles/v1"}
HOLDING = ("PENDING", "ACTIVE")
UNSUPPORTED = ("sink", "sinkCredential", "devicePorts", "applicationServerPorts")  # not served: refused, never ignored
WHO = ("principal_id", "caller", "token_id", "interface", "tool", "trace_id", "traffic")  # the caller's own receipt fields
# registry fields that let a layer-derived wire property leave (products.fields is the allow-list)
SESSION_WIRE = {"qosStatus": "LV:session.qos_status", "qosProfile": "LV:session.qos_profile", "duration": "LV:session.duration",
                "applicationServer": "LV:session.application_server", "startedAt": "LV:session.started_at",
                "expiresAt": "LV:session.expires_at", "statusInfo": "LV:session.status_info"}
PROFILE_WIRE = {"description": "LV:qos_profile.description", "status": "LV:qos_profile.status", "priority": "LV:qos_profile.priority",
                "packetDelayBudget": "LV:qos_profile.packet_delay_budget", "minDuration": "LV:qos_profile.min_duration",
                "maxDuration": "LV:qos_profile.max_duration"}
OPERATIONS = {
    QOD: (
        {"op": "create-session", "asks": "Give one of your terminals at an open site a QoS profile for a duration.", "request": "CreateSession", "read_only": False},
        {"op": "get-session", "asks": "Read one of your sessions.", "request": "SessionRef", "read_only": True},
        {"op": "delete-session", "asks": "End one of your sessions and release its capacity.", "request": "SessionRef", "read_only": False},
        {"op": "retrieve-sessions", "asks": "List your sessions for one terminal.", "request": "RetrieveSessionsInput", "read_only": True},
    ),
    PROFILES: (
        {"op": "retrieve-qos-profiles", "asks": "List the QoS profiles the network publishes.", "request": "QosProfileDeviceRequest", "read_only": True},
        {"op": "get-qos-profile", "asks": "Read one QoS profile by name.", "request": "ProfileRef", "read_only": True},
    ),
}
REFS = {"SessionRef": {"type": "object", "additionalProperties": False, "required": ["sessionId"],
                       "properties": {"sessionId": {"type": "string", "format": "uuid"}}},
        "ProfileRef": {"type": "object", "additionalProperties": False, "required": ["name"],
                       "properties": {"name": {"type": "string", "pattern": "^[a-zA-Z0-9_.-]+$", "minLength": 3, "maxLength": 256}}}}


@cache
def specs() -> dict[str, contract.Spec]:
    return {QOD: contract.Spec(yaml.safe_load((PIN / "quality-on-demand.yaml").read_text(encoding="utf-8"))),
            PROFILES: contract.Spec(yaml.safe_load((PIN / "qos-profiles.yaml").read_text(encoding="utf-8")))}


def api_of(product: dict | None) -> str | None:
    """`quality-on-demand` or `qos-profiles` when this gateway serves the product as an action or request-time one."""
    return product.get("camara_api") if product and product.get("source_mode") == "request_time" and product.get("camara_api") in OPERATIONS else None


def input_schema(api: str, op: dict) -> dict:
    """An MCP tool's input schema, from the pinned CAMARA definition: flattened to one object, as MCP requires."""
    if op["request"] in REFS:
        return REFS[op["request"]]
    spec = specs()[api]
    schema = contract.json_schema(spec.doc, {"$ref": f"#/components/schemas/{op['request']}"})
    if "allOf" not in schema:
        return schema
    flat: dict = {"type": "object", "properties": {}, "required": []}
    for part in schema["allOf"]:
        flat["properties"].update(part.get("properties", {}))
        flat["required"] += part.get("required", [])
    # what this gateway serves of it: one device by phone number, no notifications, no ports
    for key in UNSUPPORTED:
        flat["properties"].pop(key, None)
    flat["required"] = [r for r in flat["required"] if r not in UNSUPPORTED]
    if op["request"] == "CreateSession":
        flat["required"].append("device")  # 2-legged: the device is how the request names its subject
    flat["additionalProperties"] = False
    return flat


def dt(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def vouched(r: SourceResult, *states: str) -> bool:
    """The layer answered, 200, and the overlay is in one of `states`: it vouches for the end."""
    return r.state == "RESPONDED" and r.http_status == 200 and (r.body or {}).get("state") in states


class Sessions:
    """QoD sessions. Shares the site orders' call setup and the layer's client; the order's states are the order's."""

    def __init__(self, service: AnswerService, orders: SiteOrders):
        self.service, self.db, self.orders = service, service.db, orders

    @property
    def client(self) -> layer.FulfilmentClient:
        return self.orders.client

    def ensure_indexes(self) -> None:
        s = self.db[SESSIONS]
        s.create_index("session_id", unique=True, name="session_id_unique")
        # one session holds a device at a time, atomically
        s.create_index([("device_hash", 1), ("environment", 1)], unique=True, name="device_environment_holding",
                       partialFilterExpression={"state": {"$in": list(HOLDING)}})
        s.create_index([("site_order_id", 1), ("state", 1)], name="site_order_state")
        s.create_index([("state", 1), ("expires_at", 1)], name="state_expires")  # the sweeper's: what is due, oldest first
        s.create_index([("application_id", 1), ("environment", 1), ("created_at", -1)], name="application_environment_created")
        self.db[RESERVATIONS].create_index("reservation_id", unique=True, name="reservation_id_unique")

    # ----- the doors -----------------------------------------------------------------------------------------------

    def create(self, product_id: str, body, headers: dict, interface: str = "rest", tool: str | None = None) -> tuple[int, object, dict]:
        o = self.orders
        ctx = o.begin(product_id, headers, "action", interface, tool, "SESSION_CREATE", serves=lambda p: api_of(p) == QOD, new_id=None)
        if not isinstance(ctx, Ctx):
            return ctx
        ctx.steps = []
        ctx.receipt["session_id"] = str(uuid.uuid4())  # allocated for the attempt (as a site order's id): a refusal names it too
        session = None
        try:
            o.admit(ctx)
            phone = self.validate(body)
            o.entitle(ctx)
            digest = msisdn_hash(phone)  # at the edge: nothing after this holds the number
            site, terminal, order = self.locate(ctx, digest)
            ctx.receipt["site_order_id"] = order["site_order_id"]  # every receipt from here on is linked to the order
            o.quota(ctx)
            profile = self.profile(ctx, body["qosProfile"])
            session = self.new_session(ctx, body, digest, site, terminal, order, profile)
            if not self.take_capacity(session, ctx.now):
                self.sweep(session, ctx.now)  # the sweeper's pass may not have come yet: a session past its duration may be holding the unit
                if not self.take_capacity(session, ctx.now):
                    self.db[SESSIONS].update_one({"session_id": session["session_id"]}, {"$set": {"state": "REFUSED", "refused_reason": "CAPACITY"}})
                    self.db[RESERVATIONS].update_one({"reservation_id": session["reservation_id"]}, {"$set": {"state": "REJECTED"}})
                    raise Answer(409, "CAPACITY_EXHAUSTED", ("CAPACITY",))  # the layer is never asked
            return self.fulfil(ctx, session, body)
        except Answer as a:
            return self.finish(ctx, session, None, a, body)

    def delete(self, product_id: str, session_id: str, headers: dict, interface: str = "rest", tool: str | None = None):
        o = self.orders
        ctx = o.begin(product_id, headers, "action", interface, tool, "SESSION_END", serves=lambda p: api_of(p) == QOD, new_id=None)
        if not isinstance(ctx, Ctx):
            return ctx
        session = None
        ctx.receipt["session_id"] = session_id
        try:
            o.admit(ctx)
            o.entitle(ctx)
            o.quota(ctx)
            session = self.db[SESSIONS].find_one({"session_id": session_id, "application_id": ctx.receipt["application_id"],
                                                  "environment": ctx.environment}, {"_id": 0})
            if session is None or session["state"] != "ACTIVE":  # nothing running to end
                raise Answer(404, "NOT_FOUND")
            ctx.receipt["site_order_id"] = session["site_order_id"]
            ref = session["fulfilment"]["overlay_ref"]
            result = self.client.overlay_cancellation(ref, "ended by the buyer", ctx.receipt["request_id"])
            ctx.source = o.source_of([("cancellation", result)])
            ctx.fulfilment = {**session["fulfilment"]}
            if not vouched(result, "ended", "expired"):
                raise Answer(503, "UNAVAILABLE")  # the layer didn't vouch for the end: the session stays ACTIVE, its unit held
            ended = dt(result.body["endedAt"]) if result.body.get("endedAt") else ctx.now
            ctx.fulfilment.update(state=result.body["state"], reasons=[])
            if not self.end(session, "DELETE_REQUESTED", ended):  # another end got there first and released the unit
                raise Answer(404, "NOT_FOUND")
            ctx.readiness = self.current(ctx, result.body.get("endedAt"))
            return self.finish(ctx, {**session, "state": "ENDED"}, "ENDED", None, None)
        except Answer as a:
            return self.finish(ctx, session, None, a, None)

    def get(self, product_id: str, session_id: str | None, body, headers: dict, interface: str = "rest", tool: str | None = None):
        """One session (`session_id`), or (None) a device's sessions from `body`'s device. An invocation receipt either way."""
        o = self.orders
        ctx = o.begin(product_id, headers, "invocation", interface, tool, None, serves=lambda p: api_of(p) == QOD, new_id=None)
        if not isinstance(ctx, Ctx):
            return ctx
        try:
            o.admit(ctx)
            o.entitle(ctx)
            take_brake(self.db, ctx.caller, ctx.now, True)  # the principal's rate limit, before anything is read
            flt = {"application_id": ctx.receipt["application_id"], "environment": ctx.environment}
            if session_id is not None:
                found = self.db[SESSIONS].find_one({**flt, "session_id": session_id}, {"_id": 0})
                if found is None:
                    raise Answer(404, "NOT_FOUND")
                rows = [found]
            else:
                phone = self.device_of(body, specs()[QOD], "RetrieveSessionsInput")
                digest = msisdn_hash(phone)
                if self.site_of(ctx, digest) is None:
                    raise Answer(404, "IDENTIFIER_NOT_FOUND", ("ENTITLEMENT",))
                rows = sorted(self.db[SESSIONS].find({**flt, "device_hash": digest}), key=lambda s: s["created_at"], reverse=True)
        except Answer as a:
            return self.finish(ctx, None, None, a, body)
        rows = [self.reconcile(s) for s in rows]  # a session past the layer's duration is ended as the layer answers
        out = [self.wire(ctx.product, s) for s in rows]
        payload = out[0] if session_id is not None else out
        ctx.readiness = {"state": "FRESH", **ctx.obj, "dependencies": {}}  # the gateway's own record: no feed read
        ctx.receipt.update({"coverage": "standard: the QoD sessions the application holds", "authorization": {"decision": "PERMIT", "reasons": []},
                            "readiness": ctx.readiness, "sources_read": [], "result": {"state": "EXECUTED", "answer_snapshot": payload},
                            "transport": self.orders.transport(ctx, 200, None, None),
                            "rating": self.rating(ctx, "EXECUTED"),
                            "request_hash": request_hash(body if isinstance(body, dict) else {}, None)})
        if session_id is not None:
            ctx.receipt["session_id"] = session_id
        self.service.store(ctx.receipt)
        return 200, payload, {**ctx.out_headers, "X-Receipt-Id": ctx.receipt["receipt_id"]}

    # ----- the steps -----------------------------------------------------------------------------------------------

    @staticmethod
    def device_of(body, spec: contract.Spec, schema: str) -> str:
        """The phone number the request names. A body off the contract is 400; no device 422 (400 for a read, which
        declares no MISSING_IDENTIFIER); a device without a phone number 422 UNSUPPORTED_IDENTIFIER."""
        if not isinstance(body, dict) or not spec.complies(body, schema):
            raise Answer(400, "INVALID_ARGUMENT", ("SCHEMA",))
        device = body.get("device")
        if device is None:
            raise Answer(422 if schema == "CreateSession" else 400, "MISSING_IDENTIFIER" if schema == "CreateSession" else "INVALID_ARGUMENT",
                         () if schema == "CreateSession" else ("SCHEMA",))
        if not isinstance(device.get("phoneNumber"), str):
            raise Answer(422, "UNSUPPORTED_IDENTIFIER")
        return device["phoneNumber"]

    def validate(self, body) -> str:
        phone = self.device_of(body, specs()[QOD], "CreateSession")
        if any(k in body for k in UNSUPPORTED):  # notifications and flow ports aren't served here: refused, never ignored
            raise Answer(400, "INVALID_ARGUMENT", ("SCHEMA",))
        return phone

    def site_of(self, ctx: Ctx, digest: str) -> tuple[dict, str] | None:
        """The buyer's own active site holding this device, and the buyer's reference for it."""
        site = self.db[SITES].find_one({"devices.msisdn_hash": digest, "organisation_id": ctx.application.get("organisation_id"),
                                        "status": "active"}, {"_id": 0})
        if site is None:
            return None
        return site, next(d["device_ref"] for d in site["devices"] if d["msisdn_hash"] == digest)

    def locate(self, ctx: Ctx, digest: str) -> tuple[dict, str, dict]:
        """(site, the buyer's terminal reference, the active site order): or the same 404 whatever is missing."""
        found = self.site_of(ctx, digest)
        order = None
        if found:
            order = self.db[ORDERS].find_one({"site_ref": found[0]["site_ref"], "environment": ctx.environment, "state": "ACTIVE",
                                              "organisation_id": ctx.application.get("organisation_id")}, {"_id": 0})
        if order is None:
            raise Answer(404, "IDENTIFIER_NOT_FOUND", ("ENTITLEMENT",))
        return found[0], found[1], order

    def profile(self, ctx: Ctx, name: str) -> dict:
        """The profile as the layer publishes it, or 422: a profile it doesn't offer is refused before a session is asked."""
        result = self.client.profiles(ctx.receipt["request_id"])
        ctx.steps.append(("profiles", result))
        ctx.source = self.orders.source_of(ctx.steps)
        if result.state != "RESPONDED" or result.http_status != 200:
            raise Answer(503, "UNAVAILABLE")
        found = next((p for p in result.body["profiles"] if p["name"] == name), None)
        if found is None or found["status"] != "ACTIVE":
            raise Answer(422, "QUALITY_ON_DEMAND.QOS_PROFILE_NOT_APPLICABLE")
        return found

    def new_session(self, ctx: Ctx, body: dict, digest: str, site: dict, terminal: str, order: dict, profile: dict) -> dict:
        session_id, reservation_id = ctx.receipt["session_id"], f"res-{uuid.uuid4().hex[:20]}"
        price = ctx.product.get("price") or {}
        session = {"session_id": session_id, "reservation_id": reservation_id, "organisation_id": ctx.application.get("organisation_id"),
                   "partner_id": ctx.application.get("partner_id"), "application_id": ctx.receipt["application_id"],
                   "product_id": ctx.product["product_id"], "environment": ctx.environment, "site_order_id": order["site_order_id"],
                   "site_ref": site["site_ref"], "terminal_ref": terminal, "device_hash": digest, "area": site["area"],
                   "profile": profile["name"], "application_server": body["applicationServer"], "duration_requested_s": body["duration"],
                   "fulfilment": {"layer": layer.layer_name(), "intent_ref": order["fulfilment"]["intent_ref"]},
                   "promised": {"profile": profile["name"]}, "state": "PENDING", "budget_held": False, "created_at": ctx.now, "receipt_ids": []}
        session = {k: v for k, v in session.items() if v is not None}
        if self.db[SESSIONS].find_one({"device_hash": digest, "environment": ctx.environment, "state": {"$in": list(HOLDING)}}):
            raise Answer(409, "CONFLICT", message="SESSION_CONFLICT")  # one session holds a device at a time
        try:
            self.db[SESSIONS].insert_one(dict(session))
        except DuplicateKeyError:
            raise Answer(409, "CONFLICT", message="SESSION_CONFLICT") from None
        reservation = {"reservation_id": reservation_id, "application_id": session["application_id"], "product_id": session["product_id"],
                       "qos_profile": profile["name"], "device_ref": digest, "app_server": next(iter(body["applicationServer"].values())),
                       "window": {"start": ctx.now, "end": ctx.now}, "area": site["area"], "environment": ctx.environment,
                       "site_order_id": order["site_order_id"], "session_id": session_id, "created_at": ctx.now,
                       "price": {"amount": price.get("amount", 0), "currency": price.get("currency", "GBP"), "unit": price.get("unit")},
                       "state": "REQUESTED"}
        self.db[RESERVATIONS].insert_one({k: v for k, v in reservation.items() if v is not None and v != {}})
        return session

    def take_capacity(self, session: dict, now: datetime) -> bool:
        """One atomic conditional increment on the area's budget for the profile (a window, when it has one, must hold
        now): it matches only while committed < budget, so it can't overshoot, concurrent sessions included."""
        taken = self.db[BUDGETS].find_one_and_update(
            {"product_id": session["product_id"], "area": session["area"], "profile": session["profile"], "unit": "sessions",
             "$expr": {"$lt": ["$committed", "$budget"]},
             "$or": [{"window": {"$exists": False}}, {"window.start": {"$lte": now}, "window.end": {"$gt": now}}]},
            {"$inc": {"committed": 1}})
        if taken is not None:
            session.update(budget_id=taken["budget_id"], budget_held=True)
            self.db[SESSIONS].update_one({"session_id": session["session_id"]}, {"$set": {"budget_id": taken["budget_id"], "budget_held": True}})
        return taken is not None

    def release(self, session: dict) -> None:
        self.db[BUDGETS].update_one({"budget_id": session["budget_id"], "committed": {"$gt": 0}}, {"$inc": {"committed": -1}})

    def fulfil(self, ctx: Ctx, session: dict, body: dict) -> tuple[int, object, dict]:
        """Ask the layer for the overlay. It admits and grants the duration, or rejects; the gateway records its answer."""
        held = {"layer": layer.layer_name(), "intent_ref": session["fulfilment"]["intent_ref"]}
        ctx.fulfilment = held
        request = {"deviceRef": session["terminal_ref"], "profile": session["profile"], "durationSeconds": body["duration"],
                   "applicationServer": body["applicationServer"], "requestRef": session["session_id"]}
        result = self.client.overlay(held["intent_ref"], request, ctx.receipt["request_id"])
        ctx.steps.append(("overlay", result))
        ctx.source = self.orders.source_of(ctx.steps)
        if result.state != "RESPONDED" or result.http_status != 201:
            self.close(session, "FAILED", held)
            raise Answer(503, "UNAVAILABLE")  # transport: the layer didn't answer, or answered off its interface
        overlay = result.body
        held.update(overlay_ref=overlay["overlayId"], state=overlay["state"])
        if overlay["state"] == "rejected":  # decided: the layer would not. The unit returns; the reasons stay on the receipt
            held["reasons"] = overlay.get("reasons", [])
            self.close(session, "REJECTED", held, ended_at=ctx.now)
            ctx.readiness = self.current(ctx, None)
            return self.finish(ctx, {**session, "state": "REJECTED", "ended_at": ctx.now}, "REJECTED", None, body)
        if overlay["state"] != "active" or not overlay.get("expiresAt"):
            self.close(session, "FAILED", held)
            raise Answer(503, "UNAVAILABLE")
        held["reasons"] = []
        granted, started, expires = overlay["grantedDurationSeconds"], dt(overlay["startedAt"]), dt(overlay["expiresAt"])
        session.update(state="ACTIVE", fulfilment=held, duration_granted_s=granted, started_at=started, expires_at=expires,
                       promised={"profile": session["profile"], "duration_s": granted})
        self.db[SESSIONS].update_one({"session_id": session["session_id"]}, {"$set": {
            "state": "ACTIVE", "fulfilment": held, "duration_granted_s": granted, "started_at": started, "expires_at": expires,
            "promised": session["promised"]}})
        self.db[RESERVATIONS].update_one({"reservation_id": session["reservation_id"]}, {"$set": {"state": "CONFIRMED", "window.end": expires}})
        ctx.readiness = self.current(ctx, overlay["startedAt"])
        return self.finish(ctx, session, "ACTIVE", None, body)

    def close(self, session: dict, state: str, held: dict, ended_at: datetime | None = None) -> None:
        """A session that ends without being active: its state and the layer's answer recorded, its unit returned once."""
        was = session.get("budget_held")
        update = {"state": state, "budget_held": False, "fulfilment": held, **({"ended_at": ended_at} if ended_at else {})}
        session.update(update)
        self.db[SESSIONS].update_one({"session_id": session["session_id"]}, {"$set": update})
        self.db[RESERVATIONS].update_one({"reservation_id": session["reservation_id"]},
                                         {"$set": {"state": "REJECTED" if state in ("REJECTED", "FAILED") else "EXPIRED"}})
        if was:
            self.release(session)

    def end(self, session: dict, reason: str, ended_at: datetime) -> bool:
        """ACTIVE → ENDED, conditionally: two ends release one unit. True when this call ended it."""
        mine = self.db[SESSIONS].update_one({"session_id": session["session_id"], "state": "ACTIVE"},
                                            {"$set": {"state": "ENDED", "end_reason": reason, "ended_at": ended_at, "budget_held": False}})
        if mine.matched_count != 1:
            return False
        if session.get("budget_held"):
            self.release(session)
        self.db[RESERVATIONS].update_one({"reservation_id": session["reservation_id"]}, {"$set": {"state": "EXPIRED", "window.end": ended_at}})
        return True

    # ----- ends the buyer didn't ask for ---------------------------------------------------------------------------

    def reconcile(self, session: dict) -> dict:
        """A session past the duration the layer granted is ended as the layer answers: asked, never assumed. If the
        layer can't be reached the session stays as it was, and is asked again next time."""
        now = self.service.clock()
        if session["state"] != "ACTIVE" or session["expires_at"] > now:
            return session
        trace = f"req-{uuid.uuid4().hex[:20]}"
        result = self.client.overlay_state(session["fulfilment"]["overlay_ref"], trace)
        if not vouched(result, "expired", "ended"):
            return session
        expired = result.body["state"] == "expired"
        ended = session["expires_at"] if expired else dt(result.body.get("endedAt") or iso(now))
        if self.end(session, "DURATION_EXPIRED" if expired else "NETWORK_TERMINATED", ended):
            self.end_receipt(session, "EXPIRED" if expired else "ENDED", None, [("overlay_state", result)], result.body["state"])
        return self.db[SESSIONS].find_one({"session_id": session["session_id"]}, {"_id": 0}) or session

    def sweep(self, session: dict, now: datetime) -> None:
        """A budget is wanted and full: end the sessions on it that the layer says are over."""
        for s in self.db[SESSIONS].find({"product_id": session["product_id"], "area": session["area"], "profile": session["profile"],
                                         "state": "ACTIVE", "expires_at": {"$lte": now}}):
            self.reconcile(s)

    def end_for_site(self, ctx: Ctx, order: dict) -> None:
        """The site order is being cancelled: each of its sessions is ended through the layer, which must vouch, and
        receipted, before the order is. A layer that doesn't vouch for one leaves the order ACTIVE (503)."""
        for session in self.db[SESSIONS].find({"site_order_id": order["site_order_id"], "state": "ACTIVE"}):
            result = self.client.overlay_cancellation(session["fulfilment"]["overlay_ref"], "its site order was cancelled", ctx.receipt["request_id"])
            gone = result.state == "RESPONDED" and result.http_status == 404  # the layer holds no such overlay: nothing left to end there
            if not gone and not vouched(result, "ended", "expired"):
                ctx.source = self.orders.source_of([("session cancellation", result)])
                raise Answer(503, "UNAVAILABLE")
            ended = dt(result.body["endedAt"]) if not gone and result.body.get("endedAt") else ctx.now
            if self.end(session, "NETWORK_TERMINATED", ended):
                who = {k: ctx.receipt[k] for k in WHO if k in ctx.receipt}
                self.end_receipt(session, "SITE_ENDED", who, [("cancellation", result)], "ended" if gone else result.body["state"])

    def end_receipt(self, session: dict, outcome: str, who: dict | None, steps: list, layer_state: str) -> None:
        """The receipt of an end the buyer's own call didn't make (a duration that passed; its site order cancelled): the
        session's application, the caller's identity when a call caused it, and the layer's answer."""
        product = self.db["products"].find_one({"product_id": session["product_id"]}, {"_id": 0})
        application = self.db["buyers"].find_one({"buyer_id": session["application_id"]}, {"_id": 0}) or {}
        now = self.service.clock()
        receipt = {
            "receipt_id": f"rcpt-{uuid.uuid4().hex[:20]}", "kind": "action", "ts": now, "environment": session["environment"],
            "request_id": f"req-{uuid.uuid4().hex[:20]}", "organisation_id": application.get("organisation_id"),
            "partner_id": application.get("partner_id"), "application_id": session["application_id"], **(who or {}),
            "route": application.get("route"), "attribution_basis": application.get("attribution_basis"),
            "product_id": product["product_id"], "product_name": product.get("name"), "product_line": product.get("product_line"),
            "api_version": product["api_version"], "release_id": (product.get("release") or {}).get("release_id"),
            "contract_mode": product.get("contract_mode"), "tier_delivered": product.get("tier"), "purpose": product.get("purpose"),
            "legal_basis": product["legal_basis_required"], "sources_read": [DEPENDENCY], "outcome_ref": None,
            "session_id": session["session_id"], "site_order_id": session["site_order_id"],
        }
        grant = entitlements.entitle(self.db, product, session["application_id"], session["environment"], now).grant
        if grant is not None:
            receipt.update(grant_id=grant["grant_id"], entitlement=entitlement_note(grant))
        dep = next(iter(self.db["source_dependencies"].find({"dependency_id": DEPENDENCY}, {"_id": 0})), {})
        obj = {"objective_ms": int(dep["objective_watermark_age_ms"])} if dep.get("objective_watermark_age_ms") is not None else {}
        held = {**session["fulfilment"], "state": layer_state, "reasons": []}
        receipt.update({
            "action": {"event": "SESSION_END", "outcome": outcome}, "coverage": "operator-defined: the session's declared fields",
            "authorization": {"decision": "PERMIT", "reasons": []},
            "readiness": {"state": "FRESH", **obj, "dependencies": {DEPENDENCY: {"role": "facts", "state": "current", **obj}}},
            "result": {"state": "EXECUTED", "fulfilment": held},
            "transport": {"state": "RESPONDED", "http_status": None, "error_code": None, "correlation_id": f"corr-{uuid.uuid4().hex[:16]}",
                          "attempt": 1, "source": self.orders.source_of(steps)},
            "rating": self.session_rating(product, grant, session["environment"], application.get("cost_centre"), True),
            "request_hash": request_hash({"sessionId": session["session_id"]}, None),
        })
        self.service.store(receipt)
        self.db[SESSIONS].update_one({"session_id": session["session_id"]}, {"$push": {"receipt_ids": receipt["receipt_id"]}})

    # ----- the end of a call ---------------------------------------------------------------------------------------

    @staticmethod
    def session_rating(product: dict, grant: dict | None, environment: str, cost_centre: str | None, executed: bool) -> dict:
        """A session is priced per minute and its minutes are known only when it ends and is measured: until then
        nothing is rated, in any environment, and the receipt says why."""
        r = rating(product, grant, environment, "PERMIT", "EXECUTED" if executed else "NOT_EXECUTED", cost_centre)
        if r["state"] in ("RATED", "INTERNAL_CHARGEBACK"):
            return {"state": "NON_BILLABLE_TEST", **{k: r[k] for k in ("unit", "rating_profile") if k in r},
                    "reason": "per session minute: rated when the session's delivery is measured"}
        return r

    def rating(self, ctx: Ctx, result: str, decision: str = "PERMIT") -> dict:
        return self.session_rating(ctx.product, ctx.grant, ctx.environment, ctx.application.get("cost_centre"), decision == "PERMIT" and result == "EXECUTED")

    @staticmethod
    def current(ctx: Ctx, at: str | None) -> dict:
        """The layer answered now: its own as-of is what it said, when it said one (never one of ours)."""
        out = {"state": "FRESH", **ctx.obj, "dependencies": {DEPENDENCY: {"role": "facts", "state": "current", **ctx.obj}}}
        if at:
            moment = dt(at)
            out["as_of"] = {"sessions": moment}
            ctx.receipt["facts_as_of"] = {"sessions": moment}
        return out

    def wire(self, product: dict, s: dict) -> dict:
        """The session as the buyer sees it (QoD's SessionInfo): its identity always, each other property only if its
        field is allowed. The layer's reasons never appear: a rejected session is UNAVAILABLE and NETWORK_TERMINATED."""
        allowed = set(product.get("fields") or [])
        state = s["state"]
        out = {"sessionId": s["session_id"]}
        status = "AVAILABLE" if state == "ACTIVE" else "REQUESTED" if state == "PENDING" else "UNAVAILABLE"
        info = {"ENDED": s.get("end_reason")}.get(state, None if state in ("ACTIVE", "PENDING") else "NETWORK_TERMINATED")
        if state == "ENDED" and s.get("started_at") and s.get("ended_at"):
            duration = max(1, round((s["ended_at"] - s["started_at"]).total_seconds()))
        else:
            duration = s.get("duration_granted_s") or s["duration_requested_s"]
        due = s.get("expires_at") if state == "ACTIVE" else s.get("ended_at")  # QoD: due while available, the end once unavailable
        wire = {"qosStatus": status, "qosProfile": s["profile"], "duration": duration, "applicationServer": s.get("application_server"),
                "startedAt": iso(s["started_at"]) if s.get("started_at") else None, "expiresAt": iso(due) if due else None,
                "statusInfo": info}
        out.update({k: v for k, v in wire.items() if v is not None and SESSION_WIRE[k] in allowed})
        return out

    def finish(self, ctx: Ctx, session: dict | None, outcome: str | None, refusal: Answer | None, body) -> tuple[int, object, dict]:
        """The receipt, once, and the response. `outcome` is a session's declared end state when the call succeeded
        (ACTIVE, REJECTED, ENDED); `refusal` a non-2xx outcome."""
        receipt = ctx.receipt
        headers = {**ctx.out_headers, "X-Receipt-Id": receipt["receipt_id"], **(refusal.headers if refusal else {})}
        if refusal is None:
            status = 201 if ctx.event == "SESSION_CREATE" else 204
            payload = self.wire(ctx.product, session) if ctx.event == "SESSION_CREATE" else None
        else:
            status, payload = refusal.status, {"status": refusal.status, "code": refusal.code, "message": refusal.message}
        decision = "DENY" if refusal and refusal.reasons else "PERMIT"
        executed = refusal is None and outcome in ("ACTIVE", "ENDED")
        if receipt["kind"] == "action":
            receipt["action"] = {"event": ctx.event, "outcome": outcome or ("FAILED" if refusal.status == 503 else "REFUSED")}
        result = {"state": "EXECUTED" if executed else "NOT_EXECUTED"}
        if receipt["kind"] == "action" and session is not None:
            if executed and ctx.event == "SESSION_CREATE":
                result["promised"] = session["promised"]
            if ctx.fulfilment:
                result["fulfilment"] = {k: v for k, v in ctx.fulfilment.items() if v is not None}
        receipt.update({
            "coverage": "operator-defined: the session's declared fields" if executed else "none",
            "authorization": {"decision": decision, "reasons": list(refusal.reasons) if refusal else []},
            "readiness": ctx.readiness, "result": result,
            "transport": self.orders.transport(ctx, status, refusal.code if refusal else None, ctx.source),
            "rating": self.rating(ctx, "EXECUTED" if executed else "NOT_EXECUTED", decision),
            "request_hash": request_hash(body if isinstance(body, dict) else {}, None),
        })
        self.service.store(receipt)
        if session is not None and receipt["kind"] == "action":
            self.db[SESSIONS].update_one({"session_id": session["session_id"]}, {"$push": {"receipt_ids": receipt["receipt_id"]}})
        return status, payload, headers


class QosProfiles:
    """QoS Profiles: the profiles the layer publishes, projected through the product's allow-list. A request-time
    pull from the layer (the request-time discipline), receipted as an invocation."""

    def __init__(self, service: AnswerService, orders: SiteOrders):
        self.service, self.db, self.orders = service, service.db, orders

    def call(self, product_id: str, name: str | None, body, headers: dict, interface: str = "rest", tool: str | None = None):
        o = self.orders
        ctx = o.begin(product_id, headers, "invocation", interface, tool, None, serves=lambda p: api_of(p) == PROFILES, new_id=None)
        if not isinstance(ctx, Ctx):
            return ctx
        spec = specs()[PROFILES]
        try:
            o.admit(ctx)
            if name is None and (not isinstance(body, dict) or not spec.complies(body, "QosProfileDeviceRequest")):
                raise Answer(400, "INVALID_ARGUMENT", ("SCHEMA",))
            if name is not None and not spec.complies(name, "QosProfileName"):
                raise Answer(400, "INVALID_ARGUMENT", ("SCHEMA",))
            o.entitle(ctx)
            o.quota(ctx)
            result = o.client.profiles(ctx.receipt["request_id"])
            ctx.source = o.source_of([("profiles", result)])
            if result.state != "RESPONDED" or result.http_status != 200:
                raise Answer(503, "UNAVAILABLE")
            published = result.body["profiles"]
            if name is not None:
                published = [p for p in published if p["name"] == name]
                if not published:
                    raise Answer(404, "NOT_FOUND")
            else:
                published = [p for p in published if (body.get("name") in (None, p["name"])) and (body.get("status") in (None, p["status"]))]
        except Answer as a:
            return self.finish(ctx, None, a, body)
        payload = [self.project(ctx.product, p) for p in published]
        payload = payload[0] if name is not None else payload
        ctx.readiness = {"state": "FRESH", **ctx.obj, "dependencies": {DEPENDENCY: {"role": "facts", "state": "current", **ctx.obj}}}
        return self.finish(ctx, payload, None, body)

    @staticmethod
    def project(product: dict, p: dict) -> dict:
        """CAMARA's QosProfile from the layer's: the name always, each other property only if its field is allowed."""
        allowed = set(product.get("fields") or [])
        wire = {"description": p.get("description"), "status": p["status"], "priority": p.get("priority"),
                "packetDelayBudget": {"value": p["packetDelayBudgetMs"], "unit": "Milliseconds"} if p.get("packetDelayBudgetMs") else None,
                "minDuration": {"value": p["minDurationSeconds"], "unit": "Seconds"},
                "maxDuration": {"value": p["maxDurationSeconds"], "unit": "Seconds"}}
        return {"name": p["name"], **{k: v for k, v in wire.items() if v is not None and PROFILE_WIRE[k] in allowed}}

    def finish(self, ctx: Ctx, payload, refusal: Answer | None, body):
        receipt = ctx.receipt
        headers = {**ctx.out_headers, "X-Receipt-Id": receipt["receipt_id"], **(refusal.headers if refusal else {})}
        if refusal is not None:
            status, payload = refusal.status, {"status": refusal.status, "code": refusal.code, "message": refusal.message}
        else:
            status = 200
        decision = "DENY" if refusal and refusal.reasons else "PERMIT"
        executed = refusal is None
        receipt.update({
            "coverage": "standard: the layer's published profiles, the product's allowed fields" if executed else "none",
            "authorization": {"decision": decision, "reasons": list(refusal.reasons) if refusal else []},
            "readiness": ctx.readiness, "result": {"state": "EXECUTED", "answer_snapshot": payload} if executed else {"state": "NOT_EXECUTED"},
            "transport": self.orders.transport(ctx, status, refusal.code if refusal else None, ctx.source),
            "rating": rating(ctx.product, ctx.grant, ctx.environment, decision, "EXECUTED" if executed else "NOT_EXECUTED",
                             ctx.application.get("cost_centre")),
            "request_hash": request_hash(body if isinstance(body, dict) else {}, None),
        })
        self.service.store(receipt)
        return status, payload, headers
