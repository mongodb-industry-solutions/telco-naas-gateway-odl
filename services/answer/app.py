"""The answer service: answers from the product-scoped fact record, governed at
the answer, with one append-only receipt per call (receipts v0.4, five dimensions).

  POST /p/{product_id}/{base}/{operation}   {apiRoot} = /p/{product_id}; {base} is the product's API's path:
       /sim-swap/v2/check · /sim-swap/v2/retrieve-date        CAMARA SIM Swap r3.3
       /device-swap/v1/check · /device-swap/v1/retrieve-date  CAMARA Device Swap r4.3
       /device-roaming-status/v1/retrieve                     CAMARA Device Roaming Status r1.2
       /call-forwarding-signal/v0.4/unconditional-call-forwardings · /call-forwardings
                                                              CAMARA Call Forwarding Signal r3.3
       /facts/v0/retrieve                                     operator-defined: exactly the product's fields
       /fiber-availability/v0/check                           operator API, request-time: an external fiber-availability
                                                              service asked at the answer
  GET  /health

One route for every product: the product is read live, its API's adapter (services/answer/adapters) says what the
operation means and validates against the product's own contract (imported, or generated for operator-defined), and
the same governance runs for all. A new product on a served API is a catalog entry, never a route.

Deterministic, no model on the path. In order:
  0 published       the product's status: a draft, or a validated product for anyone but the operator's
                    test application, is the gateway's unreceipted 404, as an unknown product
  1 validate        against the product's contract   400 INVALID_ARGUMENT / OUT_OF_RANGE, 422 MISSING_IDENTIFIER
  2 entitlement     status × environment (services/governance/entitlement.py): an explicit grant, or the implicit
                    sandbox-default / studio-default; then the number rule where it applies       403 PERMISSION_DENIED
                    (DENY [ENTITLEMENT] or [LINE_NOT_WHITELISTED] on the receipt, never on the wire)
  3 read            the record by msisdn_hash                                       404 IDENTIFIER_NOT_FOUND
  4 legal basis     legal_basis[product.purpose].status == granted (basis recorded, not matched); withdrawn,
                    expired or no entry → 403 PERMISSION_DENIED. The reason and the version live on the receipt
                    (DENY [LEGAL_BASIS]), never on the wire: a partner never learns a subscriber's choices
  5 authorization   the consent feed beyond its objective (the DPO's setting) with the record saying granted
    readiness       → 503 UNAVAILABLE, generic, on every product: PERMIT · OBJECTIVE_BREACHED · NOT_EXECUTED
    applicability   an adapter that needs a fact (roaming) and the line has none   422 SERVICE_NOT_APPLICABLE
  6 facts readiness the answer's feeds beyond the product's objective: answer_marked answers and says so;
                    refuse_if_stale (the grant's choice) → 503 DATA_FRESHNESS_UNAVAILABLE, declared by the product
  7 quota           one atomic per-window counter (quota_windows)                  429 QUOTA_EXCEEDED
  8 project         through products.fields[]; premium appends exactly its catalog extension_fields
  9 receipt         validated against receipts.schema.json, then one insert_one; never updated
 10 respond         CAMARA body or ErrorInfo; x-correlator echoed; X-Receipt-Id on every receipted response

A request-time product (`request_time`) follows the same order with no subscriber record: validate against its authored
contract, entitlement, the product's declared legal basis (no subscriber record holds one), quota, then the call to
the system of record (services/answer/adapters/fiber_availability.py). A timeout or failure there is transport on the
receipt (PERMIT · NOT_EXECUTED) and 503 UNAVAILABLE on the wire, never an authorization denial; readiness is the
response's own version and as-of against the product's objective; an incomplete search is INDETERMINATE, answered and
never billed. The receipt keeps a hash of the request, never the location.

Every code on the wire is one the operation declares in the imported spec, one the product declares in its
extension_errors, or Commonalities' generic 5xx (undocumented by default): the contract tests check it.

The caller (services/answer/auth.py): a bearer token from the gateway's own token endpoint, for one
application, one environment and one purpose. An absent, invalid or expired token, or one naming no principal or
application here, is 401 UNAUTHENTICATED with no receipt: there is nobody to attribute it to (the gateway's refusal).
X-Environment says which environment's endpoint was called and must be the token's; the token's purpose must be the
product's (receipted DENY [ENVIRONMENT] / [PURPOSE]). An unknown product path is 404 NOT_FOUND, also unreceipted. Every
other outcome, denials included, writes exactly one receipt, naming the principal and the token it relied on.
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from bson import json_util
from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from jsonschema import Draft7Validator
from pymongo.errors import DuplicateKeyError

from services.answer import auth, contract
from services.answer.timing import collect, header as timing_header, timed
from services.answer import readiness as ready
from services.answer.adapters import (ADAPTERS, adapter_for, call_forwarding, fiber_availability, generated_contract, operator_defined,
                                      roaming_status, swaps)
from services.answer.adapters.values import data_status, extension_values, utc
from services.governance import entitlement as entitlements
from services.governance import legal_basis
from sim.envelope import ENVIRONMENTS, utc_iso
from sim.identity import msisdn_hash
from sim.kafka import REPO_ROOT

RECEIPTS = "receipts"
QUOTA = "quota_windows"
RECEIPT_SCHEMA = Draft7Validator(json.loads((REPO_ROOT / "schemas" / "receipts.schema.json").read_text(encoding="utf-8")),
                                 format_checker=Draft7Validator.FORMAT_CHECKER)
WINDOWS = {"minute": timedelta(minutes=1), "hour": timedelta(hours=1), "day": timedelta(days=1)}
MONITORED_DAYS = swaps.MONITORED_DAYS  # the windows, 2,400 h (the specs' maxAge maximum)
MESSAGES = {
    "INVALID_ARGUMENT": "The request body does not comply with the API schema.",
    "OUT_OF_RANGE": "maxAge is beyond the allowed range.",
    "MISSING_IDENTIFIER": "The phone number must be provided in the request body.",
    "MISSING_DEVICE": "The device must be provided in the request body.",
    "UNSUPPORTED_IDENTIFIER": "None of the provided device identifiers is supported: identify the device by its phoneNumber.",
    "SERVICE_NOT_APPLICABLE": "The service is not available for the provided identifier.",
    "UNAUTHENTICATED": "Request not authenticated due to missing, invalid, or expired credentials.",
    "NOT_FOUND": "The requested resource does not exist.",
    "PERMISSION_DENIED": "Client does not have sufficient permissions to perform this action.",
    "IDENTIFIER_NOT_FOUND": "Device identifier not found.",
    "TOO_MANY_REQUESTS": "Rate limit reached.",
    "QUOTA_EXCEEDED": "Out of resource quota.",
    "UNAVAILABLE": "Service Unavailable.",
    "DATA_FRESHNESS_UNAVAILABLE": "Refused rather than answered stale: the data is beyond this product's freshness objective.",
    "ALREADY_EXISTS": "An order for this site is already in place.",  # site connectivity
    "CONFLICT": "The order is not in a state that allows this.",
    "CAPACITY_EXHAUSTED": "No capacity is available for this region.",
    "SESSION_CONFLICT": "A session is already in place for this device.",  # QoD
    "QUALITY_ON_DEMAND.QOS_PROFILE_NOT_APPLICABLE": "The requested QoS profile is not available for creating a session.",
}
FRESHNESS_CODE = "DATA_FRESHNESS_UNAVAILABLE"


class Answer(Exception):
    """A non-200 outcome: its HTTP status and CAMARA code; `receipted` is False for the gateway's own refusals."""

    def __init__(self, status: int, code: str, reasons: tuple = (), receipted: bool = True, headers: dict | None = None,
                 message: str | None = None):
        super().__init__(code)
        self.status, self.code, self.reasons, self.receipted, self.headers = status, code, list(reasons), receipted, headers or {}
        self.message = MESSAGES.get(message or code)  # None: the raiser (subscriptions) words its own


def window_start(now: datetime, window: str) -> datetime:
    if window == "day":
        return now.replace(hour=0, minute=0, second=0, microsecond=0)
    if window == "hour":
        return now.replace(minute=0, second=0, microsecond=0)
    return now.replace(second=0, microsecond=0)


def take_quota(db, grant: dict, now: datetime) -> tuple[bool, datetime]:
    """One atomic increment per call, refused at the limit; correct under concurrency without a transaction.

    The filter only matches a window below its limit. At the limit the upsert collides with the existing window
    (_id) and raises DuplicateKeyError. When two first calls create a window at once, the loser retries once
    without upserting, so it isn't refused by mistake. This is cheaper than the alternatives (a transaction, or a read before each write).
    """
    quota = grant["quota"]
    start = window_start(now, quota["window"])
    end = start + WINDOWS[quota["window"]]
    if int(quota["limit"]) <= 0:  # nothing allowed: the upsert below would otherwise create the window at n = 1
        return False, end
    # an implicit entitlement (sandbox-default, studio-default) counts per (application, product) under its own key
    key = f"{grant.get('quota_key') or grant['grant_id']}|{quota['window']}|{utc_iso(start)}"
    flt = {"_id": key, "n": {"$lt": int(quota["limit"])}}
    update = {"$inc": {"n": 1}, "$setOnInsert": {"grant_id": grant["grant_id"], "product_id": grant.get("product_id"),
                                                 "window_start": start, "expires_at": end + timedelta(days=1)}}
    try:
        db[QUOTA].find_one_and_update(flt, update, upsert=True)
        return True, end
    except DuplicateKeyError:
        return db[QUOTA].find_one_and_update(flt, {"$inc": {"n": 1}}) is not None, end


def take_brake(db, caller: auth.Caller, now: datetime, too_many: bool = True) -> None:
    """The principal's rate limit: one window per principal across every product it calls,
    counted like a grant's quota. Beyond it: 429 with DENY [RATE_LIMIT], before the grant's quota is touched.
    `too_many`: the contract declares Commonalities' TOO_MANY_REQUESTS (rate limiting); else its QUOTA_EXCEEDED."""
    limit = caller.principal.get("rate_limit")
    if not limit:
        return
    key = f"principal:{caller.principal_id}"
    allowed, window_end = take_quota(db, {"grant_id": key, "quota_key": key, "quota": limit}, now)
    if not allowed:
        retry = max(1, int((window_end - now).total_seconds()))
        raise Answer(429, "TOO_MANY_REQUESTS" if too_many else "QUOTA_EXCEEDED", ("RATE_LIMIT",),
                     headers={"Retry-After": str(retry)})


def declares_too_many(product: dict, operation: str, registry: dict | None) -> bool:
    return "TOO_MANY_REQUESTS" in contract.allowed_codes(product, operation, registry).get(429, set())


def validate(operation: str, body, spec: contract.Spec | None = None, strict: bool = False,
             identifier: str = "phoneNumber", empty_invalid: bool = False) -> tuple[str, int | None]:
    """The request body against the product's contract: (E.164 number, maxAge or None). CAMARA codes on failure.
    `strict` (an adapter whose test definitions require it, or a contract with additionalProperties: false) refuses
    unknown body properties. `identifier` "device": the line is named by a CAMARA device object. `empty_invalid`: no
    body or {} is 400 (Call Forwarding Signal's 400.1 and 400.2), a body without the number still 422."""
    spec = spec or contract.Spec(contract.spec())
    if not isinstance(body, dict) or (empty_invalid and not body):
        raise Answer(400, "INVALID_ARGUMENT", ("SCHEMA",))
    if identifier == "device":
        return validate_device(body, spec), None
    if (strict or spec.strict(operation)) and set(body) - spec.properties(operation):
        raise Answer(400, "INVALID_ARGUMENT", ("SCHEMA",))
    phone = body.get("phoneNumber")
    if phone is None:
        raise Answer(422, "MISSING_IDENTIFIER", ("SCHEMA",))  # 2-legged access: the number must be in the body
    if not isinstance(phone, str) or not spec.phone_pattern().match(phone):
        raise Answer(400, "INVALID_ARGUMENT", ("SCHEMA",))
    bounds = spec.max_age(operation)
    if bounds is None:
        return phone, None
    age = body.get("maxAge", bounds["default"])
    if not isinstance(age, int) or isinstance(age, bool) or age < bounds["minimum"]:
        raise Answer(400, "INVALID_ARGUMENT", ("SCHEMA",))
    if age > bounds["maximum"]:
        raise Answer(400, "OUT_OF_RANGE", ("SCHEMA",))
    return phone, age


def validate_device(body: dict, spec: contract.Spec) -> str:
    """A device object (Device Roaming Status): valid against the spec's Device schema, each identifier against its
    own; the line is named by its phoneNumber, the one identifier this operator supports. 2-legged access only, so
    the device must be given (no token identifies one)."""
    device = body.get("device")
    if device is None:
        raise Answer(422, "MISSING_IDENTIFIER", ("SCHEMA",), message="MISSING_DEVICE")
    if not isinstance(device, dict) or not spec.complies(device, "Device"):
        raise Answer(400, "INVALID_ARGUMENT", ("SCHEMA",))  # {} included: the schema's minProperties is 1
    if device.get("phoneNumber") is None:
        raise Answer(422, "UNSUPPORTED_IDENTIFIER", ("SCHEMA",))
    return device["phoneNumber"]


NOUN_OF_FAMILY = {a.families[0]: a.noun for a in ADAPTERS.values() if len(a.families) == 1}  # "device change", "roaming report"


def project(product: dict, operation: str, record: dict, max_age_h: int | None, receipt_id: str, now: datetime,
            facts: dict, registry: dict | None = None) -> tuple[dict, str]:
    """The response body from the record, through the product's allow-list only, and the receipt's coverage. The
    adapter answers the operation; the declared extension fields are read by field_id (adapters/values.py)."""
    adapter = adapter_for(product)
    if adapter.api is None:
        body, entry = operator_defined.project(product, registry or {}, record, max_age_h, now), None
    elif adapter.api == "device-roaming-status":
        body, entry = roaming_status.project(product, record)
    elif adapter.api == "call-forwarding-signal":
        body, entry = call_forwarding.project(operation, record)
    else:
        body, entry = swaps.project(adapter.families[0], operation, record, max_age_h, now)
    if not product.get("extension_fields"):
        return body, ("operator-defined: exactly the selected fields" if adapter.api is None else "standard: the locked CAMARA response")
    if isinstance(body, list):  # an array response (/call-forwardings) has nowhere to carry an extension field
        return body, "partial: " + "; ".join(f"{e['name']} absent (an array response carries no extension fields)"
                                             for e in product["extension_fields"] if e["name"] != "watermarkAgeMs")
    values = extension_values(product, record, entry, receipt_id, facts, adapter.families[0] if adapter.families else None,
                              now=now, max_age_h=max_age_h)
    absent = []
    for field in product.get("extension_fields", []):
        name = field["name"]
        if values.get(name) is not None:
            body[name] = values[name]
        elif name != "watermarkAgeMs":  # present only when STALE, by design: not a gap in coverage
            absent.append((name, field.get("field_id")))
    if not absent:
        return body, "full"

    def why(field_id: str | None) -> str:
        if not field_id:
            return "not available"
        head, _, rest = field_id.partition(".")
        family = rest if head == "as_of" else head
        if family != (adapter.families[0] if adapter.families else None) and family in NOUN_OF_FAMILY:
            return f"no {NOUN_OF_FAMILY[family]} on record"  # another family's field: its own noun, never within maxAge
        if field_id.startswith("as_of.") or adapter.api is None:
            return f"no {adapter.noun} on record"
        return f"no {adapter.noun} " + ("within maxAge" if operation == "check" else "on record")
    return body, "partial: " + "; ".join(f"{n} absent ({why(f)})" for n, f in absent)


def request_hash(body, number_hash: str | None) -> str:
    """sha256 of the canonical request body, with the number replaced by its hash (numbers stay at the edge)."""
    safe = dict(body) if isinstance(body, dict) else {"_body": str(type(body).__name__)}
    if isinstance(safe.get("phoneNumber"), str):
        safe["phoneNumber"] = number_hash or msisdn_hash(safe["phoneNumber"])
    if isinstance(safe.get("device"), dict) and isinstance(safe["device"].get("phoneNumber"), str):
        safe["device"] = {**safe["device"], "phoneNumber": number_hash or msisdn_hash(safe["device"]["phoneNumber"])}
    return hashlib.sha256(json.dumps(safe, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


INTERNAL = "internal-chargeback"  # the rating profile of an internal application's grant


def rating(product: dict, grant: dict | None, environment: str, decision: str, result: str,
           cost_centre: str | None = None) -> dict:
    price = product.get("price") or {}
    profile = (grant or {}).get("rating_profile") or product.get("rating_profile")
    base = {"unit": price.get("unit"), **({"rating_profile": profile} if profile else {})}
    base = {k: v for k, v in base.items() if v is not None}
    if decision == "DENY":
        return {"state": "NON_BILLABLE_TEST", **base, "reason": "denied: a refusal is never billed"}
    if result == "INDETERMINATE":
        return {"state": "NON_BILLABLE_TEST", **base, "reason": "indeterminate: an incomplete answer is never billed"}
    if result != "EXECUTED":
        return {"state": "NON_BILLABLE_TEST", **base, "reason": "not executed: nothing was answered"}
    if environment != "production":
        return {"state": "NON_BILLABLE_TEST", **base, "reason": f"{environment}: test traffic, never billed"}
    if profile == INTERNAL:  # real usage by the operator's own channel, rated to its cost centre, not revenue
        return {"state": "INTERNAL_CHARGEBACK", **base, "quantity": 1, "amount": price.get("amount"),
                "currency": price.get("currency"), **({"cost_centre": cost_centre} if cost_centre else {})}
    return {"state": "RATED", **base, "quantity": 1, "amount": price.get("amount"), "currency": price.get("currency")}


find_grant = entitlements.find_grant  # the explicit grant; entitlements.entitle decides with the product's status


def entitlement_note(grant: dict) -> dict:
    """What the receipt says about the entitlement it relied on: a grant, or an implicit sentinel with its quota."""
    return {"basis": grant["grant_id"] if grant.get("implicit") else "grant",
            "quota": {"limit": grant["quota"]["limit"], "window": grant["quota"]["window"]}}


def validate_receipt(receipt: dict) -> None:
    stored = json.loads(json_util.dumps(receipt, json_options=json_util.RELAXED_JSON_OPTIONS))
    errors = sorted(RECEIPT_SCHEMA.iter_errors(stored), key=str)
    if errors:
        raise RuntimeError(f"receipt {receipt['receipt_id']} would not validate: {errors[0].message}")


def write_receipt(db, receipt: dict) -> None:
    """The only write to `receipts`: validated, inserted once, never updated (append-only). Timed."""
    with timed("receipt"):
        validate_receipt(receipt)
        db[RECEIPTS].insert_one(receipt)


class AnswerService:
    def __init__(self, db, workspace: Callable[[], dict], clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
                 source: fiber_availability.GeoHubClient | None = None, ring: auth.KeyRing | None = None, fulfilment=None):
        from services.answer.sessions import QosProfiles, Sessions  # import this module: not at the top
        from services.answer.site_orders import SiteOrders

        self.db, self.workspace, self.clock, self.ring = db, workspace, clock, ring  # ring None: the .demo signing key
        self.source = source or fiber_availability.GeoHubClient()  # the request-time source: one session per service
        self.site_orders = SiteOrders(self, fulfilment)  # site connectivity, the first action product
        self.sessions = Sessions(self, self.site_orders)  # QoD sessions at an open site
        self.qos_profiles = QosProfiles(self, self.site_orders)

    def ensure_indexes(self) -> None:
        r = self.db[RECEIPTS]
        r.create_index("receipt_id", unique=True, name="receipt_id_unique")
        r.create_index([("application_id", 1), ("environment", 1), ("ts", -1)], name="application_environment_ts")
        r.create_index([("subscriber_ref", 1), ("ts", -1)], name="subscriber_ts")
        r.create_index([("grant_id", 1), ("ts", -1)], name="grant_ts")
        r.create_index([("principal_id", 1), ("ts", -1)], name="principal_ts")  # the Agents view, the fleet check
        r.create_index([("traffic", 1), ("ts", -1)], name="traffic_ts")  # the all-agents runtime view, polled every 2 s
        self.db[QUOTA].create_index("expires_at", expireAfterSeconds=0, name="expires_at_ttl")
        self.site_orders.ensure_indexes()
        self.sessions.ensure_indexes()

    def route(self, product_id: str, path: str) -> tuple[dict, str] | None:
        """(product, operation) when `path` is one of the product's API's operations under its base; else None."""
        product = self.db["products"].find_one({"product_id": product_id}, {"_id": 0})
        adapter = adapter_for(product) if product else None
        if adapter is None or not adapter.served or product.get("delivery") == "push":
            return None
        base, _, operation = ("/" + path.strip("/")).rpartition("/")
        if base != adapter.base or operation not in {o.path for o in adapter.operations}:
            return None
        return product, operation

    def registry(self, product: dict) -> dict | None:
        """The field registry by id, for an operator-defined product's generated contract (None for an imported or
        authored one)."""
        if not generated_contract(product):
            return None
        return {f["field_id"]: f for f in self.db["field_registry"].find({"field_id": {"$in": product.get("fields", [])}}, {"_id": 0})}

    def answer(self, product_id: str, path: str, body, headers: dict, interface: str = "rest",
               tool: str | None = None) -> tuple[int, dict, dict]:
        """(HTTP status, JSON body, response headers). Writes exactly one receipt unless the gateway refuses first.
        `path` is what follows /p/{product_id}: the API's base and the operation, e.g. sim-swap/v2/check. `interface`
        and `tool`: the door the call came through (mcp, with the tool's name), said on the receipt."""
        now = self.clock()
        correlator = headers.get("x-correlator")
        out_headers = {}
        if correlator is not None:
            out_headers["x-correlator"] = correlator
        routed = self.route(product_id, path)
        if routed is None:  # no such product, an API no adapter serves, or an operation it doesn't have
            return self.error(Answer(404, "NOT_FOUND", receipted=False), out_headers)
        product, operation = routed
        adapter = adapter_for(product)
        registry = self.registry(product)
        spec = contract.spec_for(product, registry)
        try:
            with timed("identity"):
                caller = auth.identify(self.db, headers, now, self.ring)
        except auth.Unauthenticated:
            return self.error(Answer(401, "UNAUTHENTICATED", receipted=False), {**out_headers, **auth.challenge()})
        application, app_id = caller.application, caller.application_id
        environment = auth.requested_environment(caller, headers)
        if environment not in ENVIRONMENTS:
            return self.error(Answer(401, "UNAUTHENTICATED", receipted=False), {**out_headers, **auth.challenge()})
        if not entitlements.published(product, app_id):  # not published: as unknown as a product that doesn't exist
            return self.error(Answer(404, "NOT_FOUND", receipted=False), out_headers)

        receipt_id, request_id = f"rcpt-{uuid.uuid4().hex[:20]}", f"req-{uuid.uuid4().hex[:20]}"
        correlation = correlator if correlator and contract.correlator_pattern().match(correlator) else f"corr-{uuid.uuid4().hex[:16]}"
        receipt = {
            "receipt_id": receipt_id, "kind": "invocation", "ts": now, "environment": environment, "request_id": request_id,
            "organisation_id": application.get("organisation_id"), "partner_id": application.get("partner_id"),
            "application_id": app_id, **auth.receipt_fields(caller, headers, interface, tool),
            "route": application.get("route"), "attribution_basis": application.get("attribution_basis"),
            "product_id": product_id, "product_name": product.get("name"), "product_line": product.get("product_line"),
            "api_version": product["api_version"],
            "release_id": (product.get("release") or {}).get("release_id"), "contract_mode": product.get("contract_mode"),
            "tier_delivered": product.get("tier"), "purpose": product.get("purpose"),
            "sources_read": list(product.get("source_dependencies", [])), "outcome_ref": None,
        }
        if adapter.request_time:
            return self.request_time(product, spec, body, receipt, application, environment, now, correlator,
                                     correlation, out_headers, caller, headers)
        grant, record = None, None
        deps = list(self.db["source_dependencies"].find({"dependency_id": {"$in": product.get("source_dependencies", [])}}, {"_id": 0}))
        by_dep = ready.marks(deps, self.workspace(), now)  # every feed's watermark at decision time, for every receipt
        facts = ready.facts(product, by_dep)
        readiness = self.readiness(facts, by_dep, None)
        try:
            if (reason := auth.screen(caller, product, headers)) is not None:  # the screen's order: environment, purpose
                raise Answer(403, "PERMISSION_DENIED", (reason,))
            if correlator is not None and not contract.correlator_pattern().match(correlator):
                raise Answer(400, "INVALID_ARGUMENT", ("SCHEMA",))
            phone, max_age_h = validate(operation, body, spec, adapter.strict_body, adapter.identifier, adapter.empty_body_invalid)
            receipt["subscriber_ref"] = msisdn_hash(phone)
            with timed("grant"):
                ent = entitlements.entitle(self.db, product, app_id, environment, now)
            if ent.grant is None:
                raise Answer(403, "PERMISSION_DENIED", (ent.reason or "ENTITLEMENT",))
            grant = ent.grant
            receipt["grant_id"] = grant["grant_id"]
            receipt["entitlement"] = entitlement_note(grant)
            if not auth.in_scope(caller, product):  # the principal's allow-list: after the grant, so it only narrows
                raise Answer(403, "PERMISSION_DENIED", ("PRINCIPAL_SCOPE",))
            if ent.whitelist and not entitlements.whitelisted(self.db, receipt["subscriber_ref"]):
                raise Answer(403, "PERMISSION_DENIED", ("LINE_NOT_WHITELISTED",))  # the number rule
            record = self.db["subscriber_facts"].find_one({"identifiers.msisdn_hash": receipt["subscriber_ref"]})
            if record is None:
                raise Answer(404, "IDENTIFIER_NOT_FOUND")
            readiness = self.readiness(facts, by_dep, record, families=self.families(product))
            self.proof(receipt, record, self.families(product))
            basis = (record.get("legal_basis") or {}).get(product["purpose"])
            receipt.update(legal_basis.receipt_fields(basis))  # G4: the basis, how it stands, its version
            if basis is None or basis.get("status") != "granted":  # absent, withdrawn or expired: the reason stays here
                raise Answer(403, "PERMISSION_DENIED", ("LEGAL_BASIS",))
            behind = ready.authorization(by_dep)
            if behind:  # can't vouch the legal basis is still in force: the subscriber's protection, no opt-out
                readiness = self.readiness(facts, by_dep, record, behind, self.families(product))
                raise Answer(503, "UNAVAILABLE")
            if adapter.requires_fact and not any(record.get(f) for f in adapter.families):
                raise Answer(422, "SERVICE_NOT_APPLICABLE")  # never told this line's state: no guess (roaming)
            if facts["beyond"] and ready.behaviour(product, grant)[0] == "refuse_if_stale":
                declared = {(e["status"], e["code"]) for e in product.get("extension_errors", [])}
                raise Answer(503, FRESHNESS_CODE if (503, FRESHNESS_CODE) in declared else "UNAVAILABLE")
            with timed("quota"):
                take_brake(self.db, caller, now, declares_too_many(product, operation, registry))
                allowed, window_end = take_quota(self.db, grant, now)
            if not allowed:
                retry = max(1, int((window_end - now).total_seconds()))
                raise Answer(429, "QUOTA_EXCEEDED", ("QUOTA",), headers={"Retry-After": str(retry)})
            answer, coverage = project(product, operation, record, max_age_h, receipt_id, now, facts, registry)
        except Answer as a:
            return self.refused(a, receipt, product, grant, readiness, correlation, body, out_headers)
        receipt.update({
            "coverage": coverage,
            "authorization": {"decision": "PERMIT", "reasons": []},
            "readiness": readiness,
            "result": {"state": "EXECUTED", "answer_snapshot": answer, "data_status": data_status(facts),
                       **({"no_fact": absent} if (absent := self.no_fact(adapter, record)) else {})},
            "transport": {"state": "RESPONDED", "http_status": 200, "error_code": None, "correlation_id": correlation, "attempt": 1},
            "rating": rating(product, grant, environment, "PERMIT", "EXECUTED"),
            "request_hash": request_hash(body, receipt.get("subscriber_ref")),
        })
        self.store(receipt)
        return 200, answer, {**out_headers, "X-Receipt-Id": receipt_id}

    @staticmethod
    def no_fact(adapter, record: dict) -> list[str]:
        """The families answered from absence (an adapter for which none is a defined answer): said on the receipt."""
        return [f for f in adapter.families if not record.get(f)] if adapter.answers_from_absence else []

    @staticmethod
    def families(product: dict) -> tuple[str, ...]:
        """The families the answer is made from: its adapter's, or an operator-defined product's fields' (as-of fields
        name their family after the dot)."""
        adapter = adapter_for(product)
        if adapter and adapter.families:
            return adapter.families
        out = []
        for f in product.get("fields", []):
            head, _, rest = f.partition(".")
            fam = rest if head == "as_of" else head
            if fam not in out:
                out.append(fam)
        return tuple(out)

    @staticmethod
    def readiness(facts: dict, by_dep: dict, record: dict | None, behind: dict | None = None,
                  families: tuple[str, ...] = ("sim_changes",)) -> dict:
        """The receipt's readiness: the facts' state, or the authorization feed that was behind; every feed listed.
        The as-of and the source lag are the answer's families' (the first family's lag)."""
        if behind:
            out = {"state": "OBJECTIVE_BREACHED", **({"watermark_age_ms": behind["age_ms"]} if "age_ms" in behind else {}),
                   **({"objective_ms": behind["objective_ms"]} if "objective_ms" in behind else {})}
        else:
            out = {k: v for k, v in facts.items() if k in ("state", "watermark_age_ms", "objective_ms")}
        out["dependencies"] = by_dep
        if record:
            read = (*families, "legal_basis")
            as_of = {f: utc(v) for f, v in (record.get("as_of") or {}).items() if f in read and v}
            if as_of:
                out["as_of"] = as_of
            first = families[0] if families else None
            merged, newest = (record.get("merge_time") or {}).get(first), (record.get("as_of") or {}).get(first)
            if merged and newest:
                out["source_lag_ms"] = round((utc(merged) - utc(newest)).total_seconds() * 1000)  # signed, never clamped
        return out

    @staticmethod
    def proof(receipt: dict, record: dict, answer_families: tuple[str, ...] = ("sim_changes",)) -> None:
        families = (*answer_families, "legal_basis")
        as_of = {f: utc(v) for f, v in (record.get("as_of") or {}).items() if f in families and v}
        merged = {f: utc(v) for f, v in (record.get("merge_time") or {}).items() if f in families and v}
        if as_of:
            receipt["facts_as_of"] = as_of
        if merged:
            receipt["merge_time"] = merged

    def request_time(self, product: dict, spec, body, receipt: dict, application: dict, environment: str, now: datetime,
                     correlator: str | None, correlation: str, out_headers: dict, caller: auth.Caller,
                     headers: dict) -> tuple[int, dict, dict]:
        """Govern the call, ask the system of record at the answer, project its response, receipt it. There
        is no subscriber record: the number rule has nothing to apply to, and the legal basis is the product's declared one (an
        address check on the customer's behalf: contract). Nothing the source returns is stored but the receipt's
        snapshot of the governed answer."""
        deps = list(self.db["source_dependencies"].find({"dependency_id": {"$in": product.get("source_dependencies", [])}}, {"_id": 0}))
        dep = next((d for d in deps if d.get("mechanism") == "REQUEST-TIME-API"), {"dependency_id": "request-time"})
        dep_id = dep["dependency_id"]
        objective = (product.get("freshness") or {}).get("objective_watermark_age_ms")
        obj = {"objective_ms": int(objective)} if objective is not None else {}
        readiness = {"state": "OBJECTIVE_BREACHED", **obj,  # nothing read yet: an unknown age can't be vouched for
                     "dependencies": {dep_id: {"role": "facts", "state": "unknown", **obj}}}
        receipt["sources_read"] = [dep_id]
        cost_centre = application.get("cost_centre")
        grant, source = None, None
        try:
            if (reason := auth.screen(caller, product, headers)) is not None:  # the screen's order: environment, purpose
                raise Answer(403, "PERMISSION_DENIED", (reason,))
            if correlator is not None and not contract.correlator_pattern().match(correlator):
                raise Answer(400, "INVALID_ARGUMENT", ("SCHEMA",))
            if not isinstance(body, dict) or not spec.complies(body, "FiberAvailabilityRequest"):
                raise Answer(400, "INVALID_ARGUMENT", ("SCHEMA",))
            with timed("grant"):
                ent = entitlements.entitle(self.db, product, receipt["application_id"], environment, now)
            if ent.grant is None:
                raise Answer(403, "PERMISSION_DENIED", (ent.reason or "ENTITLEMENT",))
            grant = ent.grant
            receipt["grant_id"] = grant["grant_id"]
            receipt["entitlement"] = entitlement_note(grant)
            receipt["legal_basis"] = product["legal_basis_required"]
            if not auth.in_scope(caller, product):  # the principal's allow-list: after the grant, so it only narrows
                raise Answer(403, "PERMISSION_DENIED", ("PRINCIPAL_SCOPE",))
            with timed("quota"):
                take_brake(self.db, caller, now, "TOO_MANY_REQUESTS" in spec.declared_codes("check").get(429, set()))
                allowed, window_end = take_quota(self.db, grant, now)
            if not allowed:
                retry = max(1, int((window_end - now).total_seconds()))
                raise Answer(429, "QUOTA_EXCEEDED", ("QUOTA",), headers={"Retry-After": str(retry)})
            location = body["location"]
            source = self.source.availability(location["lat"], location["lng"], int(body.get("radiusM", 300)), receipt["request_id"])
            if source.state != "RESPONDED":  # the system of record didn't answer, or answered nothing we can vouch for
                raise Answer(503, "UNAVAILABLE")
            doc = source.body
            prov = fiber_availability.provenance(doc)
            at = fiber_availability.generated_at(prov)
            if at is not None:  # readiness is the response's own as-of against the product's objective
                age = max(0, round((now - at).total_seconds() * 1000))
                beyond = objective is not None and age > int(objective)
                readiness = {"state": "OBJECTIVE_BREACHED" if beyond else "FRESH", "watermark_age_ms": age, **obj,
                             "as_of": {fiber_availability.FAMILY: at}, "inventory_version": str(prov.get("generation")),
                             "dependencies": {dep_id: {"role": "facts", "state": "behind" if beyond else "current",
                                                       "age_ms": age, **obj}}}
                receipt["facts_as_of"] = {fiber_availability.FAMILY: at}
            else:  # nothing read from the occupancy simulation (no terminal in range): the system of record answered now
                beyond = False
                readiness = {"state": "FRESH", **obj, "dependencies": {dep_id: {"role": "facts", "state": "current", **obj}}}
            if beyond and ready.behaviour(product, grant)[0] == "refuse_if_stale":
                declared = {(e["status"], e["code"]) for e in product.get("extension_errors", [])}
                raise Answer(503, FRESHNESS_CODE if (503, FRESHNESS_CODE) in declared else "UNAVAILABLE")
            answer = fiber_availability.project(product, doc, receipt["receipt_id"], self.source.ref_key())
        except Answer as a:
            return self.refused(a, receipt, product, grant, readiness, correlation, body, out_headers,
                                source=source.receipt(dep_id) if source else None, cost_centre=cost_centre)
        result = "INDETERMINATE" if answer["status"] == "indeterminate" else "EXECUTED"
        receipt.update({
            "coverage": "standard: the authored operator contract",
            "authorization": {"decision": "PERMIT", "reasons": []},
            "readiness": readiness,
            "result": {"state": result, "answer_snapshot": answer, "data_status": "STALE" if beyond else "CURRENT"},
            "transport": {"state": "RESPONDED", "http_status": 200, "error_code": None, "correlation_id": correlation, "attempt": 1,
                          "source": source.receipt(dep_id)},
            "rating": rating(product, grant, environment, "PERMIT", result, cost_centre),
            "request_hash": request_hash(body, None),  # a location is personal data: its hash only
        })
        self.store(receipt)
        return 200, answer, {**out_headers, "X-Receipt-Id": receipt["receipt_id"]}

    def refused(self, a: Answer, receipt: dict, product: dict, grant: dict | None, readiness: dict,
                correlation: str, body, out_headers: dict, source: dict | None = None,
                cost_centre: str | None = None) -> tuple[int, dict, dict]:
        decision = "DENY" if a.reasons else "PERMIT"  # 404 and 503 are not denials: entitled, but not answered
        receipt.update({
            "coverage": "none",
            "authorization": {"decision": decision, "reasons": a.reasons},
            "readiness": readiness,
            "result": {"state": "NOT_EXECUTED"},
            "transport": {"state": "TIMEOUT" if (source or {}).get("state") == "TIMEOUT" else "RESPONDED",
                          "http_status": a.status, "error_code": a.code, "correlation_id": correlation, "attempt": 1,
                          **({"source": source} if source else {})},
            "rating": rating(product, grant, receipt["environment"], decision, "NOT_EXECUTED", cost_centre),
            "request_hash": request_hash(body, receipt.get("subscriber_ref")),
        })
        self.store(receipt)
        return self.error(a, {**out_headers, "X-Receipt-Id": receipt["receipt_id"]})

    def store(self, receipt: dict) -> None:
        clean = {k: v for k, v in receipt.items() if v is not None or k == "outcome_ref"}
        write_receipt(self.db, clean)

    @staticmethod
    def error(a: Answer, headers: dict) -> tuple[int, dict, dict]:
        return a.status, {"status": a.status, "code": a.code, "message": a.message}, {**headers, **a.headers}


def create_app(service: AnswerService, subscriptions=None, token_limiter=None) -> FastAPI:
    """The answers and, given `subscriptions` (a SubscriptionsAPI), the CAMARA subscriptions API; the token
    endpoint and its metadata; the MCP endpoint at /mcp (it needs the app's lifespan, which
    uvicorn and a `with TestClient(...)` run)."""
    import contextlib

    from fastapi.responses import Response
    from starlette.routing import Route

    from services.answer import mcp_endpoint
    from services.answer.token_limit import TokenLimiter
    from services.answer import sessions as sessions_module
    from services.answer import site_orders as site_orders_module

    _, manager = mcp_endpoint.build(service)

    @contextlib.asynccontextmanager
    async def lifespan(_app):
        async with manager.run():
            yield

    app = FastAPI(title="Answer service", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.router.routes.append(Route("/mcp", endpoint=mcp_endpoint.Endpoint(service, manager), methods=["GET", "POST", "DELETE"]))

    async def handle(product_id: str, path: str, request: Request) -> JSONResponse:
        raw = await request.body()
        try:
            body = json.loads(raw) if raw else {}
        except ValueError:
            body = None
        headers = {k.lower(): v for k, v in request.headers.items()}

        def call():  # in the worker thread: its steps' times collected there (services/answer/timing.py)
            with collect() as found:
                t0 = time.perf_counter()
                result = service.answer(product_id, path, body, headers)
                return result, found, (time.perf_counter() - t0) * 1000

        (status, payload, out), found, total = await run_in_threadpool(call)
        # the gateway's own time and where it went, beside the caller's round trip ("call now", the fleet check)
        return JSONResponse(payload, status_code=status, headers={**out, "Server-Timing": timing_header(found, total)})

    if subscriptions is not None:
        base = "/p/{product_id}" + contract.SUBSCRIPTION_APIS["sim-swap-subscriptions"] + "/subscriptions"

        def reply(status: int, payload, out: dict):
            if status == 204:
                return Response(status_code=204, headers=out)
            return JSONResponse(payload, status_code=status, headers=out)

        def lower(request: Request) -> dict:
            return {k.lower(): v for k, v in request.headers.items()}

        @app.post(base)
        async def create_subscription(product_id: str, request: Request):
            raw = await request.body()
            try:
                body = json.loads(raw) if raw else {}
            except ValueError:
                body = None
            return reply(*await run_in_threadpool(subscriptions.create, product_id, body, lower(request)))

        @app.get(base)
        async def list_subscriptions(product_id: str, request: Request):
            return reply(*await run_in_threadpool(subscriptions.list, product_id, lower(request)))

        @app.get(base + "/{subscription_id}")
        async def get_subscription(product_id: str, subscription_id: str, request: Request):
            return reply(*await run_in_threadpool(subscriptions.get, product_id, subscription_id, lower(request)))

        @app.delete(base + "/{subscription_id}")
        async def delete_subscription(product_id: str, subscription_id: str, request: Request):
            return reply(*await run_in_threadpool(subscriptions.delete, product_id, subscription_id, lower(request)))

    # Site connectivity: the action product's four operations, before the answers' catch-all
    orders = "/p/{product_id}" + site_orders_module.BASE + "/site-orders"

    def measured(run, *args):
        """In the worker thread: the call's steps' times and its whole (request in to response out, the fulfilment layer's
        answer included), the same `Server-Timing` the answers carry (the landing page's round trip)."""
        with collect() as found:
            t0 = time.perf_counter()
            result = run(*args)
            return result, found, (time.perf_counter() - t0) * 1000

    async def orders_call(request: Request, call, with_body: bool = False) -> JSONResponse:
        headers = {k.lower(): v for k, v in request.headers.items()}
        if with_body:
            raw = await request.body()
            try:
                body = json.loads(raw) if raw else {}
            except ValueError:
                body = None
            (status, payload, out), found, total = await run_in_threadpool(measured, call, body, headers)
        else:
            (status, payload, out), found, total = await run_in_threadpool(measured, call, headers)
        return JSONResponse(payload, status_code=status, headers={**out, "Server-Timing": timing_header(found, total)})

    @app.post(orders)
    async def create_site_order(product_id: str, request: Request):
        return await orders_call(request, lambda body, h: service.site_orders.create(product_id, body, h), with_body=True)

    @app.get(orders)
    async def list_site_orders(product_id: str, request: Request):
        return await orders_call(request, lambda h: service.site_orders.get(product_id, None, h))

    @app.get(orders + "/{site_order_id}")
    async def get_site_order(product_id: str, site_order_id: str, request: Request):
        return await orders_call(request, lambda h: service.site_orders.get(product_id, site_order_id, h))

    @app.delete(orders + "/{site_order_id}")
    async def cancel_site_order(product_id: str, site_order_id: str, request: Request):
        return await orders_call(request, lambda h: service.site_orders.cancel(product_id, site_order_id, h))

    # Quality on Demand and QoS Profiles: CAMARA's own paths, served by the sessions module
    qod, profiles = "/p/{product_id}" + sessions_module.BASE[sessions_module.QOD], "/p/{product_id}" + sessions_module.BASE[sessions_module.PROFILES]

    async def call(request: Request, run, with_body: bool = False) -> Response:
        headers = {k.lower(): v for k, v in request.headers.items()}
        if with_body:
            raw = await request.body()
            try:
                body = json.loads(raw) if raw else {}
            except ValueError:
                body = None
            (status, payload, out), found, total = await run_in_threadpool(measured, run, body, headers)
        else:
            (status, payload, out), found, total = await run_in_threadpool(measured, run, headers)
        out = {**out, "Server-Timing": timing_header(found, total)}
        return Response(status_code=204, headers=out) if status == 204 else JSONResponse(payload, status_code=status, headers=out)

    @app.post(qod + "/sessions")
    async def create_session(product_id: str, request: Request):
        return await call(request, lambda body, h: service.sessions.create(product_id, body, h), with_body=True)

    @app.get(qod + "/sessions/{session_id}")
    async def get_session(product_id: str, session_id: str, request: Request):
        return await call(request, lambda h: service.sessions.get(product_id, session_id, None, h))

    @app.delete(qod + "/sessions/{session_id}")
    async def delete_session(product_id: str, session_id: str, request: Request):
        return await call(request, lambda h: service.sessions.delete(product_id, session_id, h))

    @app.post(qod + "/retrieve-sessions")
    async def retrieve_sessions(product_id: str, request: Request):
        return await call(request, lambda body, h: service.sessions.get(product_id, None, body, h), with_body=True)

    @app.post(profiles + "/retrieve-qos-profiles")
    async def retrieve_qos_profiles(product_id: str, request: Request):
        return await call(request, lambda body, h: service.qos_profiles.call(product_id, None, body, h), with_body=True)

    @app.get(profiles + "/qos-profiles/{name}")
    async def get_qos_profile(product_id: str, name: str, request: Request):
        return await call(request, lambda h: service.qos_profiles.call(product_id, name, None, h))

    # One route for every answer, after the subscriptions API's (the first match wins): the product and its adapter
    # decide whether the path is one of its operations.
    @app.post("/p/{product_id}/{path:path}")
    async def answer(product_id: str, path: str, request: Request) -> JSONResponse:
        return await handle(product_id, path, request)

    # The gateway's own authorization server: client credentials, its metadata and its public key
    limiter = token_limiter or TokenLimiter.from_env()

    @app.post("/oauth/token")
    async def token(request: Request) -> JSONResponse:
        ctype = request.headers.get("content-type", "")
        try:
            form = dict(await request.form()) if "form" in ctype else (await request.json() if (await request.body()) else {})
        except ValueError:
            form = {}
        form = {k: v for k, v in form.items() if isinstance(v, str)} if isinstance(form, dict) else {}
        client_id, client_secret = form.get("client_id"), form.get("client_secret")
        basic = request.headers.get("authorization", "")
        if basic.lower().startswith("basic "):  # RFC 6749 §2.3.1: each half form-urlencoded
            import base64
            from urllib.parse import unquote_plus

            try:
                cid, _, sec = base64.b64decode(basic[6:]).decode().partition(":")
                client_id, client_secret = unquote_plus(cid), unquote_plus(sec)
            except ValueError:
                client_id = client_secret = None
        headers = {"Cache-Control": "no-store", "Pragma": "no-cache"}
        wait = limiter.hit(client_id, request.client.host if request.client else None)  # S3: before any scrypt
        if wait is not None:
            return JSONResponse({"error": "temporarily_unavailable", "error_description": f"Too many token requests; retry in {wait} s."},
                                status_code=429, headers={**headers, "Retry-After": str(wait)})
        if form.get("grant_type") != "client_credentials":
            return JSONResponse({"error": "unsupported_grant_type", "error_description": "Only client_credentials is supported."},
                                status_code=400, headers=headers)
        try:
            out = await run_in_threadpool(auth.issue, service.db, client_id or "", client_secret or "", service.clock(),
                                          form.get("application"), form.get("environment"), form.get("scope"), service.ring)
        except auth.TokenError as e:
            return JSONResponse(e.body(), status_code=e.status, headers=headers)
        return JSONResponse(out, headers=headers)

    @app.get("/.well-known/oauth-authorization-server")
    def as_metadata() -> dict:
        return auth.server_metadata()

    @app.get("/.well-known/oauth-protected-resource")
    def pr_metadata() -> dict:
        return auth.resource_metadata()

    @app.get("/.well-known/jwks.json")
    def jwks() -> dict:
        return (service.ring or auth.keyring()).jwks()

    @app.get("/health")
    def health() -> dict:
        ws = service.workspace()
        return {"status": "ok", "processors_known": not ws.get("error"), "api_root": "/p/{product_id}" + contract.API_BASE,
                "api_roots": {(api or "operator-defined"): "/p/{product_id}" + base for api, base in contract.SERVED_APIS.items()},
                "subscriptions_root": "/p/{product_id}" + contract.SUBSCRIPTION_APIS["sim-swap-subscriptions"] if subscriptions else None}

    return app
