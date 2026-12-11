"""The CAMARA SIM Swap Subscriptions API: how a buyer subscribes to a push product, governed and receipted.

  POST   /p/{product_id}/sim-swap-subscriptions/v0.3/subscriptions                    createSimSwapSubscription (201)
  GET    /p/{product_id}/sim-swap-subscriptions/v0.3/subscriptions                    retrieveSubscriptionList
  GET    /p/{product_id}/sim-swap-subscriptions/v0.3/subscriptions/{subscriptionId}   retrieveSubscription
  DELETE /p/{product_id}/sim-swap-subscriptions/v0.3/subscriptions/{subscriptionId}   deleteSubscription (204)

The imported definition is contracts/camara/sim-swap/r3.3/sim-swap-subscriptions.yaml (v0.3.0); its 24 test scenarios
are translated in the contract tests. Standard and premium push are two catalog products under one
CAMARA API, as with the answers: {apiRoot} = /p/{product_id}.

The caller is identified as for the answers (a bearer token from the gateway's /oauth/token, then
the environment and purpose screen), 2-legged, so the phone number is in config.subscriptionDetail. Creating checks the grant and the legal basis now, as every delivery will
again at its own moment (the emission service). Each call writes one invocation receipt, never billed: deliveries are.

Numbers stay at the edge: the subscription stores the record's id, never the number. The 201 echoes the
number the caller sent; a later GET has no number to return (subscriptionDetail.phoneNumber is optional in
CreateSubscriptionDetail), and the swapped event carries the optional data.phoneNumber from the synthetic estate (subscriptionId identifies it too).

Every subscription document, from this API or the seeds, is built by `subscription_document`.
The subscription-ended notification (deleted, max events, expired) is sent by the emission service, the only
outbound path: this module records why and when the subscription ended.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from datetime import datetime, timezone

from services.answer import contract
from services.answer import readiness as ready
from services.answer import auth
from services.answer.app import Answer, AnswerService, entitlement_note, rating, request_hash, take_brake, utc, write_receipt
from services.governance import entitlement as entitlements
from services.governance import legal_basis
from sim.envelope import ENVIRONMENTS, utc_iso
from sim.identity import msisdn_hash

SUBSCRIPTIONS = "subscriptions"
SINK = re.compile(r"^https:\/\/.+$")  # SubscriptionRequest.sink
# CloudEvents `type` SHOULD be prefixed with a reverse-DNS name of whoever defines the event. CAMARA's own types carry
# org.camaraproject; the operator's extension types carry the operator's domain: one constant, `com.example` here (a
# reserved example domain), which a real operator replaces with its own. <reverse-dns>.<api>.<version>.<what-changed>
EVENT_TYPE_NAMESPACE = "com.example"
STATUS_WIRE = {"active": "ACTIVE", "expired": "EXPIRED", "terminated": "DELETED"}
MESSAGES = {
    "INVALID_ARGUMENT": "Client specified an invalid argument, request body or query param.",
    "INVALID_PROTOCOL": "Only HTTP is supported.",
    "INVALID_CREDENTIAL": "Only Access token is supported.",
    "INVALID_TOKEN": "Only bearer token is supported.",
    "INVALID_SINK": "sink not valid for the specified protocol.",
    "UNAUTHENTICATED": "Request not authenticated due to missing, invalid, or expired credentials.",
    "PERMISSION_DENIED": "Client does not have sufficient permissions to perform this action.",
    "NOT_FOUND": "The specified resource is not found.",
    "ALREADY_EXISTS": "The resource that a client tried to create already exists.",
    "SERVICE_NOT_APPLICABLE": "The service is not available for the provided identifier.",
    "MISSING_IDENTIFIER": "The device cannot be identified.",
}


def product_types(product: dict) -> list[str]:
    """Every event type a push product can send: its per-family types, else its one `event_type`."""
    listed = [t["type"] for t in product.get("event_types") or []]
    return listed or ([product["event_type"]] if product.get("event_type") else [])


def type_for(product: dict, family: str) -> str | None:
    """The event type that names a change in `family` (the product's `event_types`); the standard type when it lists none."""
    for t in product.get("event_types") or []:
        if t["family"] == family:
            return t["type"]
    return None if product.get("event_types") else product.get("event_type")


def subscription_types(sub: dict) -> list[str]:
    """The types a stored subscription asked for: its list, or its one `event_type` (a subscription made before the list)."""
    return list(sub.get("event_types") or [sub["event_type"]])


def subscription_document(subscription_id: str, application: dict, product: dict, grant: dict, subscriber_id: str,
                          callback_url: str, environment: str, created_at: datetime, created_via: str,
                          expires: datetime | None = None, max_events: int | None = None,
                          sink_credential: dict | None = None, event_types: list[str] | None = None) -> dict:
    """One push subscription (subscriptions.schema.json), from the API or the seeds alike."""
    doc = {
        "subscription_id": subscription_id, "grant_id": grant["grant_id"], "application_id": application["buyer_id"],
        "partner_id": application.get("partner_id"), "product_id": product["product_id"], "subscriber_id": subscriber_id,
        "event_type": product["event_type"], "event_types": event_types,
        "callback": {"url": callback_url, "owner": "partner" if application.get("route") == "via_partner" else "application"},
        "environment": environment, "expires": expires, "max_events": max_events, "events_sent": 0,
        "sink_credential": sink_credential, "status": "active", "created_at": created_at, "created_via": created_via,
    }
    return {k: v for k, v in doc.items() if v is not None}


def wire(sub: dict, phone: str | None = None) -> dict:
    """The CAMARA Subscription for a stored subscription (sinkCredential is never returned)."""
    config: dict = {"subscriptionDetail": {"phoneNumber": phone} if phone else {}}
    if sub.get("expires"):
        config["subscriptionExpireTime"] = utc_iso(utc(sub["expires"]))
    if sub.get("max_events"):
        config["subscriptionMaxEvents"] = sub["max_events"]
    out = {"protocol": "HTTP", "sink": sub["callback"]["url"], "types": subscription_types(sub), "config": config,
           "id": sub["subscription_id"], "startsAt": utc_iso(utc(sub["created_at"])), "status": STATUS_WIRE[sub["status"]]}
    if sub.get("expires"):
        out["expiresAt"] = utc_iso(utc(sub["expires"]))
    return out


def rfc3339(value) -> datetime | None:
    """A date-time with a time zone (RFC 3339), or None."""
    if not isinstance(value, str) or not re.search(r"(Z|[+-]\d{2}:\d{2})$", value):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def validate(body, product: dict, now: datetime) -> dict:
    """The create request against the imported SubscriptionRequest; CAMARA codes on failure, in the spec's order of
    specificity. Returns {types, phone, sink, expires, max_events, credential}."""
    def bad(code: str = "INVALID_ARGUMENT", status: int = 400):
        return Answer(status, code, ("SCHEMA",))

    if not isinstance(body, dict) or any(k not in body for k in ("protocol", "sink", "types", "config")):
        raise bad()
    if body["protocol"] != "HTTP":
        raise bad("INVALID_PROTOCOL")
    types = body["types"]
    offered = product_types(product)  # one or more of the product's types, each at most once
    if (not isinstance(types, list) or not types or len(set(map(str, types))) != len(types)
            or any(not isinstance(t, str) or t not in offered for t in types)):
        raise bad()
    if not isinstance(body["sink"], str) or not SINK.match(body["sink"]):
        raise bad("INVALID_SINK")
    credential = None
    if "sinkCredential" in body:
        c = body["sinkCredential"]
        if not isinstance(c, dict) or c.get("credentialType") != "ACCESSTOKEN":
            raise bad("INVALID_CREDENTIAL")
        if c.get("accessTokenType") != "bearer":
            raise bad("INVALID_TOKEN")
        expires_utc = rfc3339(c.get("accessTokenExpiresUtc"))
        if not isinstance(c.get("accessToken"), str) or not c["accessToken"] or expires_utc is None:
            raise bad("INVALID_CREDENTIAL")
        credential = {"type": "ACCESSTOKEN", "access_token": c["accessToken"], "expires": expires_utc}
    config = body["config"]
    if not isinstance(config, dict) or not isinstance(config.get("subscriptionDetail"), dict):
        raise bad()
    expires = None
    if "subscriptionExpireTime" in config:
        expires = rfc3339(config["subscriptionExpireTime"])
        if expires is None or expires <= now:
            raise bad()
    max_events = config.get("subscriptionMaxEvents")
    if max_events is not None and (not isinstance(max_events, int) or isinstance(max_events, bool) or max_events < 1):
        raise bad()
    phone = config["subscriptionDetail"].get("phoneNumber")
    if phone is None:
        raise Answer(422, "MISSING_IDENTIFIER", ("SCHEMA",))  # 2-legged: the number must be in the request
    if not isinstance(phone, str) or not contract.phone_pattern().match(phone):
        raise bad()
    return {"types": types, "phone": phone, "sink": body["sink"], "expires": expires, "max_events": max_events, "credential": credential}


class SubscriptionsAPI:
    def __init__(self, db, workspace: Callable[[], dict], clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
                 ring: auth.KeyRing | None = None):
        self.db, self.workspace, self.clock, self.ring = db, workspace, clock, ring

    def ensure_indexes(self) -> None:
        s = self.db[SUBSCRIPTIONS]
        s.create_index("subscription_id", unique=True, name="subscription_id_1")  # the seed loader's name: one index, not two
        s.create_index([("subscriber_id", 1), ("product_id", 1), ("status", 1)], name="subscriber_product_status")
        s.create_index([("application_id", 1), ("product_id", 1), ("environment", 1)], name="application_product_environment")

    # -- the caller, the product, the receipt -------------------------------------------------------------------

    def _context(self, product_id: str, headers: dict, now: datetime):
        """(product, application, environment, response headers, caller), or the gateway's own unreceipted refusal."""
        out_headers = {"x-correlator": headers["x-correlator"]} if headers.get("x-correlator") is not None else {}
        product = self.db["products"].find_one({"product_id": product_id, "delivery": "push"}, {"_id": 0})
        if product is None or not contract.subscriptions_root(product):
            raise Answer(404, "NOT_FOUND", receipted=False, headers=out_headers)
        try:
            caller = auth.identify(self.db, headers, now, self.ring)
        except auth.Unauthenticated:
            raise Answer(401, "UNAUTHENTICATED", receipted=False, headers={**out_headers, **auth.challenge()}) from None
        application, app_id = caller.application, caller.application_id
        environment = auth.requested_environment(caller, headers)
        if environment not in ENVIRONMENTS:
            raise Answer(401, "UNAUTHENTICATED", receipted=False, headers={**out_headers, **auth.challenge()})
        if not entitlements.published(product, app_id):  # not published, as unknown as a product that doesn't exist
            raise Answer(404, "NOT_FOUND", receipted=False, headers=out_headers)
        return product, application, environment, out_headers, caller

    def _receipt(self, product: dict, application: dict, environment: str, now: datetime, headers: dict,
                 caller: auth.Caller) -> dict:
        correlator = headers.get("x-correlator")
        return {
            "receipt_id": f"rcpt-{uuid.uuid4().hex[:20]}", "kind": "invocation", "ts": now, "environment": environment,
            "request_id": f"req-{uuid.uuid4().hex[:20]}", "organisation_id": application.get("organisation_id"),
            "partner_id": application.get("partner_id"), "application_id": application["buyer_id"],
            **auth.receipt_fields(caller, headers), "route": application.get("route"),
            "attribution_basis": application.get("attribution_basis"), "product_id": product["product_id"],
            "product_name": product.get("name"), "product_line": product.get("product_line"),
            "api_version": product["api_version"], "release_id": (product.get("release") or {}).get("release_id"),
            "contract_mode": product.get("contract_mode"), "tier_delivered": product.get("tier"), "purpose": product.get("purpose"),
            "sources_read": list(product.get("source_dependencies", [])), "outcome_ref": None,
            "_correlation": correlator if correlator and contract.correlator_pattern().match(correlator) else f"corr-{uuid.uuid4().hex[:16]}",
        }

    def _write(self, receipt: dict, product: dict, grant: dict | None, status: int, code: str | None, reasons: list,
               executed: bool, snapshot: dict | None, body) -> str:
        decision = "DENY" if reasons else "PERMIT"
        result = "EXECUTED" if executed else "NOT_EXECUTED"
        rate = rating(product, grant, receipt["environment"], decision, result)
        if rate["state"] == "RATED":  # managing a subscription is never billed: each acknowledged delivery is
            rate = {k: v for k, v in rate.items() if k in ("unit", "rating_profile")}
            rate.update({"state": "NOT_RATED", "reason": "subscription management is not billed; each acknowledged delivery is"})
        correlation = receipt.pop("_correlation")
        receipt.update({
            "coverage": "full" if executed else "none",
            "authorization": {"decision": decision, "reasons": reasons},
            "readiness": self._readiness(product, receipt["ts"]),  # the feeds at the call; each delivery records its own
            "result": {"state": result, **({"answer_snapshot": snapshot} if snapshot is not None else {})},
            "transport": {"state": "RESPONDED", "http_status": status, "error_code": code, "correlation_id": correlation, "attempt": 1},
            "rating": rate, "request_hash": request_hash(body, receipt.get("subscriber_ref")),
            "grant_id": (grant or {}).get("grant_id"),
            "entitlement": entitlement_note(grant) if grant else None,
        })
        write_receipt(self.db, {k: v for k, v in receipt.items() if v is not None or k == "outcome_ref"})
        return receipt["receipt_id"]

    def _readiness(self, product: dict, now: datetime) -> dict:
        deps = list(self.db["source_dependencies"].find({"dependency_id": {"$in": product.get("source_dependencies", [])}}, {"_id": 0}))
        by_dep = ready.marks(deps, self.workspace(), now)
        return AnswerService.readiness(ready.facts(product, by_dep), by_dep, None)

    def _refused(self, a: Answer, receipt: dict, product: dict, grant: dict | None, out_headers: dict, body):
        rid = self._write(receipt, product, grant, a.status, a.code, a.reasons, False, None, body)
        return self.error(a, {**out_headers, "X-Receipt-Id": rid})

    @staticmethod
    def error(a: Answer, headers: dict) -> tuple[int, dict | None, dict]:
        return a.status, {"status": a.status, "code": a.code, "message": MESSAGES.get(a.code, a.code)}, {**headers, **a.headers}

    def _mine(self, product: dict, application: dict, environment: str, subscription_id: str | None = None) -> dict:
        flt = {"application_id": application["buyer_id"], "product_id": product["product_id"], "environment": environment}
        if subscription_id is not None:
            flt["subscription_id"] = subscription_id
        return flt

    def _screen(self, caller: auth.Caller, product: dict, headers: dict, now: datetime) -> None:
        """Reading or ending a subscription holds no grant check: the screen, the allow-list and the brake."""
        if (reason := auth.screen(caller, product, headers)) is not None:
            raise Answer(403, "PERMISSION_DENIED", (reason,))
        if not auth.in_scope(caller, product):
            raise Answer(403, "PERMISSION_DENIED", ("PRINCIPAL_SCOPE",))
        take_brake(self.db, caller, now)

    # -- the operations -----------------------------------------------------------------------------------------

    def create(self, product_id: str, body, headers: dict) -> tuple[int, dict | None, dict]:
        now = self.clock()
        try:
            product, application, environment, out_headers, caller = self._context(product_id, headers, now)
        except Answer as a:
            return self.error(a, a.headers)
        receipt, grant = self._receipt(product, application, environment, now, headers, caller), None
        try:
            if (reason := auth.screen(caller, product, headers)) is not None:  # the screen's order: environment, purpose
                raise Answer(403, "PERMISSION_DENIED", (reason,))
            if headers.get("x-correlator") is not None and not contract.correlator_pattern().match(headers["x-correlator"]):
                raise Answer(400, "INVALID_ARGUMENT", ("SCHEMA",))
            req = validate(body, product, now)
            receipt["subscriber_ref"] = msisdn_hash(req["phone"])
            ent = entitlements.entitle(self.db, product, application["buyer_id"], environment, now)  # status × environment
            if ent.grant is None:
                raise Answer(403, "PERMISSION_DENIED", (ent.reason or "ENTITLEMENT",))
            grant = ent.grant
            if not auth.in_scope(caller, product):  # the principal's allow-list: after the grant, so it only narrows
                raise Answer(403, "PERMISSION_DENIED", ("PRINCIPAL_SCOPE",))
            take_brake(self.db, caller, now)  # the subscriptions API declares TOO_MANY_REQUESTS
            if ent.whitelist and not entitlements.whitelisted(self.db, receipt["subscriber_ref"]):
                raise Answer(403, "PERMISSION_DENIED", ("LINE_NOT_WHITELISTED",))
            record = self.db["subscriber_facts"].find_one({"identifiers.msisdn_hash": receipt["subscriber_ref"]}, {"_id": 1, "legal_basis": 1})
            if record is None:
                raise Answer(422, "SERVICE_NOT_APPLICABLE")  # a number outside the estate: not a refusal of the buyer
            basis = (record.get("legal_basis") or {}).get(product["purpose"])
            receipt.update(legal_basis.receipt_fields(basis))  # G4, as for answers
            if basis is None or basis.get("status") != "granted":  # the reason stays on the receipt, as for answers
                raise Answer(403, "PERMISSION_DENIED", ("LEGAL_BASIS",))
            if self.db[SUBSCRIPTIONS].find_one({**self._mine(product, application, environment), "subscriber_id": record["_id"], "status": "active"}):
                raise Answer(409, "ALREADY_EXISTS")
        except Answer as a:
            return self._refused(a, receipt, product, grant, out_headers, body)
        sub = subscription_document(f"ssub-{uuid.uuid4().hex[:16]}", application, product, grant, record["_id"], req["sink"],
                                    environment, now, "api", req["expires"], req["max_events"], req["credential"],
                                    event_types=req["types"] if len(product_types(product)) > 1 else None)
        self.db[SUBSCRIPTIONS].insert_one(sub)
        rid = self._write(receipt, product, grant, 201, None, [], True, wire(sub), body)
        return 201, wire(sub, req["phone"]), {**out_headers, "X-Receipt-Id": rid}

    def list(self, product_id: str, headers: dict) -> tuple[int, list | dict | None, dict]:
        now = self.clock()
        try:
            product, application, environment, out_headers, caller = self._context(product_id, headers, now)
        except Answer as a:
            return self.error(a, a.headers)
        receipt = self._receipt(product, application, environment, now, headers, caller)
        try:
            self._screen(caller, product, headers, now)
        except Answer as a:
            return self._refused(a, receipt, product, None, out_headers, None)
        subs = sorted(self.db[SUBSCRIPTIONS].find(self._mine(product, application, environment), {"_id": 0}),
                      key=lambda s: utc(s["created_at"]))
        out = [wire(s) for s in subs]
        rid = self._write(receipt, product, None, 200, None, [], True, {"subscriptions": [s["id"] for s in out]}, None)
        return 200, out, {**out_headers, "X-Receipt-Id": rid}

    def _one(self, product_id: str, subscription_id: str, headers: dict, delete: bool) -> tuple[int, dict | None, dict]:
        now = self.clock()
        try:
            product, application, environment, out_headers, caller = self._context(product_id, headers, now)
        except Answer as a:
            return self.error(a, a.headers)
        receipt = self._receipt(product, application, environment, now, headers, caller)
        try:
            self._screen(caller, product, headers, now)
        except Answer as a:
            return self._refused(a, receipt, product, None, out_headers, None)
        sub = self.db[SUBSCRIPTIONS].find_one(self._mine(product, application, environment, subscription_id), {"_id": 0})
        if sub is None or (delete and sub["status"] != "active"):  # another client's subscription is not found, never refused
            return self._refused(Answer(404, "NOT_FOUND"), receipt, product, None, out_headers, None)
        record = self.db["subscriber_facts"].find_one({"_id": sub["subscriber_id"]}, {"identifiers": 1})
        if record:
            receipt["subscriber_ref"] = record["identifiers"]["msisdn_hash"]
        if not delete:
            rid = self._write(receipt, product, None, 200, None, [], True, wire(sub), None)
            return 200, wire(sub), {**out_headers, "X-Receipt-Id": rid}
        self.db[SUBSCRIPTIONS].update_one({"subscription_id": subscription_id, "status": "active"},
                                          {"$set": {"status": "terminated", "ended": {"reason": "SUBSCRIPTION_DELETED", "at": now}}})
        rid = self._write(receipt, product, None, 204, None, [], True, {**wire(sub), "status": "DELETED"}, None)
        return 204, None, {**out_headers, "X-Receipt-Id": rid}

    def get(self, product_id: str, subscription_id: str, headers: dict):
        return self._one(product_id, subscription_id, headers, delete=False)

    def delete(self, product_id: str, subscription_id: str, headers: dict):
        return self._one(product_id, subscription_id, headers, delete=True)
