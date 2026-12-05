"""The Sandbox's Product call: the console calls the answer service as the selected application would, over HTTP.

The console never writes to the database: the answer service does (it writes the receipt), in its own process, on
its own credential. This module is the console's only path to it, as scenarios.py is its only path to Kafka;
a test fails if ANSWER_URL is used anywhere else in services/dashboard/. Guards: any
environment (the application's client may call preproduction and production too, where Meridian's missing
contract and a production call's rating show; the receipt says `caller: console`, and settlement shows such calls
apart as simulated), the SIM Swap story's applications and the Studio's own test application, the narrative set
(sub-000001 … sub-000010), the products the answer service
serves, one call per application and product every RATE_S seconds (sandbox grants allow 100 a day). The operations and
their request bodies come from the product's API's adapter: SIM Swap and Device Swap's check and
retrieve-date, an operator-defined product's retrieve.

The console calls as a principal: `console-presenter`, acting for the selected application, with a
token from the answer service's own /oauth/token for (application, environment, the product's purpose), from the
presenter's secret in .demo/agents.json. Its receipts say `caller: console` because of who the principal is, not
because the console says so. The request shown on screen names the token, never its value.

`maxAge` is passed as typed, unchecked: 0 is a real 400 INVALID_ARGUMENT with a DENY [SCHEMA] receipt,
one more true state. If the answer service doesn't answer, the call says so plainly and nothing is recorded.
"""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable

from services.answer import contract
from services.answer.tokens import TokenClient, TokenUnavailable
from services.answer.adapters import adapter_for, generated_contract, request_body
from services.dashboard.data.workspace import RETAIL_APPLICATIONS, SCENARIO_APPLICATIONS, STORY_PRODUCT
from services.dashboard.scenarios import TEST_SUBSCRIBERS
from services.governance.entitlement import STUDIO_APP
from sim.envelope import ENVIRONMENTS
from sim.fiber_locations import BY_KEY as LOCATIONS
from sim.identity import UNKNOWN_MSISDN, msisdn

DEFAULT_URL = "http://127.0.0.1:8700"  # make answer; the demo launcher runs its own on :8800
UNKNOWN_NUMBER = "unknown"  # the `subscriber` that names the estate's number the operator doesn't hold (sim.identity.UNKNOWN_MSISDN)
PRINCIPAL = "console-presenter"  # seed/buyers.json: a presenter principal, acting for the story's applications
RATE_S = 2.0
STATUS_CACHE_S = 3.0


def answer_url() -> str:
    return os.environ.get("ANSWER_URL", DEFAULT_URL).rstrip("/")


Http = Callable[[str, str, dict | None, dict], tuple[int, dict, dict]]  # (method, url, body, headers) -> (status, json, headers)


def http(method: str, url: str, body: dict | None, headers: dict, timeout_s: float = 10.0) -> tuple[int, dict, dict]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as r:
            return r.status, json.loads(r.read() or b"{}"), {k.lower(): v for k, v in r.headers.items()}
    except urllib.error.HTTPError as e:
        try:
            payload = json.loads(e.read() or b"{}")
        except ValueError:
            payload = {}
        return e.code, payload, {k.lower(): v for k, v in e.headers.items()}


def server_timing(value: str | None) -> dict | None:
    """The answer service's own time for a call, from its `Server-Timing` header: `identity;dur=6.1, …, gateway;dur=38.2`
    as {"identity": 6.1, …, "gateway": 38.2} (milliseconds). None when the header is absent: the receipt holds no timings,
    so the landing page's round trip takes the gateway's share from here."""
    found = {}
    for part in (value or "").split(","):
        name, _, dur = part.strip().partition(";dur=")
        try:
            found[name] = float(dur)
        except ValueError:
            continue
    return found or None


_status: dict = {"at": 0.0, "value": None}


def answer_status(get: Http = http, force: bool = False) -> dict:
    """Up or down, from the answer service's own /health (cached briefly). A product marked live needs a line on
    screen that can say its service is down."""
    if not force and _status["value"] is not None and time.monotonic() - _status["at"] < STATUS_CACHE_S:
        return _status["value"]
    url = answer_url()
    try:
        code, body, _ = get("GET", f"{url}/health", None, {})
        value = {"reachable": code == 200, "url": url, "processors_known": bool(body.get("processors_known")),
                 "api_root": body.get("api_root")}
    except OSError as e:
        value = {"reachable": False, "url": url, "processors_known": False, "error": type(e).__name__}
    _status.update(at=time.monotonic(), value=value)
    return value


def max_age_value(raw: str | None):
    """As typed: blank → omitted (the spec's default), a whole number → that number, anything else → as given."""
    if raw is None or raw.strip() == "":
        return None
    text = raw.strip()
    return int(text) if text.lstrip("-").isdigit() else text


# SIM Swap premium declares `swapped` and `latestSimChange` as extensions (the push has neither); each is the standard field of one
# pull operation (check answers swapped, retrieve-date answers latestSimChange), so there it is not marked as an extension.
STANDARD_ON = {"check": {"swapped"}, "retrieve-date": {"latestSimChange"}}


class ProductCaller:
    def __init__(self, post: Http = http, clock: Callable[[], float] = time.monotonic, tokens: TokenClient | None = None):
        self._post, self._clock = post, clock
        self.tokens = tokens or TokenClient(PRINCIPAL, answer_url, post=lambda url, body: self._post("POST", url, body, {})[:2])
        self._last: dict[tuple, float] = {}
        self._lock = threading.Lock()

    def call(self, db, application_id: str, environment: str, product_id: str | None, operation: str,
             subscriber: str, max_age: str | None = None, location: str | None = None) -> dict:
        product_id = product_id or STORY_PRODUCT
        if environment not in ENVIRONMENTS:
            return {"ok": False, "reason": f"Unknown environment {environment!r}."}
        if application_id not in (*SCENARIO_APPLICATIONS, *RETAIL_APPLICATIONS, STUDIO_APP):
            return {"ok": False, "reason": "Product calls belong to the story's applications, the retail channel and the Studio's test application."}
        product = db["products"].find_one({"product_id": product_id}, {"_id": 0})
        by_location = bool(product) and (adapter_for(product) or None) is not None and adapter_for(product).identifier == "location"
        if by_location and location not in LOCATIONS:
            return {"ok": False, "reason": "A location product is called at the script's addresses only (scenario 8)."}
        if not by_location and subscriber not in TEST_SUBSCRIBERS and subscriber != UNKNOWN_NUMBER:
            return {"ok": False, "reason": "Product calls run for the narrative set only (sub-000001 … sub-000010)."}
        root = contract.api_root(product) if product else None
        if not root:
            return {"ok": False, "reason": "The answer service doesn't serve this product yet."}
        registry = None if not generated_contract(product) else {
            f["field_id"]: f for f in db["field_registry"].find({"field_id": {"$in": product.get("fields", [])}}, {"_id": 0})}
        op = next((o for o in contract.operations(product, registry) if o["id"] == operation), None)
        if op is None:
            return {"ok": False, "reason": f"Unknown operation {operation!r}."}
        key = (application_id, product_id)
        with self._lock:
            now = self._clock()
            wait = RATE_S - (now - self._last.get(key, -RATE_S))
            if wait > 0:
                return {"ok": False, "reason": f"Just called. Call again in {wait:.0f} s.", "retry_in_s": round(wait, 1)}
            self._last[key] = now

        if by_location:  # coordinates only; the address is the scenario's label
            body = {"location": {"lat": LOCATIONS[location].lat, "lng": LOCATIONS[location].lng}}
        else:
            # a number the operator doesn't hold ("Run single event"): the estate's unknown one, answered 404
            # IDENTIFIER_NOT_FOUND, receipted like any call
            body = request_body(adapter_for(product), UNKNOWN_MSISDN if subscriber == UNKNOWN_NUMBER else msisdn(TEST_SUBSCRIBERS[subscriber]))
        if op["max_age"] and (age := max_age_value(max_age)) is not None:
            body["maxAge"] = age
        path = f"{root}/{operation}"
        headers = {"X-Environment": environment, "x-correlator": f"console-{uuid.uuid4().hex[:12]}"}
        request = {"method": "POST", "path": path, "headers": dict(headers), "body": body}
        try:  # the token first (the answer service's own endpoint): unreachable there is unreachable
            token, label = self.tokens.token(application_id, environment, product["purpose"])
            request["headers"] = {"Authorization": f"Bearer <{label}>", **headers}  # never the token itself
            status, response, out = self._post("POST", answer_url() + path, body, {"Authorization": f"Bearer {token}", **headers})
        except TokenUnavailable as e:
            with self._lock:
                self._last.pop(key, None)
            return {"ok": False, "reason": f"{e} Nothing was called and nothing was recorded."}
        except OSError as e:
            with self._lock:
                self._last.pop(key, None)
            return {"ok": False, "unreachable": True, "request": request,
                    "reason": f"The answer service is not reachable at {answer_url()} ({type(e).__name__}). Nothing was "
                              f"called and nothing was recorded."}
        extension = {e["name"] for e in product.get("extension_fields", [])} if status == 200 else set()
        extension -= STANDARD_ON.get(operation, set())  # a name the operation's CAMARA response already has is standard there
        return {"ok": True, "product_id": product_id, "operation": operation,
                "subscriber_id": None if by_location else subscriber,
                "location": LOCATIONS[location].label if by_location else None,
                "request": request, "status": status, "response": response,
                "response_extension_keys": sorted(extension & set(response)),
                "receipt_id": out.get("x-receipt-id"), "correlator": out.get("x-correlator"),
                "timings": server_timing(out.get("server-timing"))}


# -- the action path: Alpenmarkt's store connectivity and the tills' boost ------------------------
# The Sandbox's scenario 7 calls the action products as the presenter, acting for Alpenmarkt's application, through the
# same door as the Product call: the answer service decides and writes every receipt, the console writes nothing. The
# calls are a script, not a free editor: the sites are the application's own registered ones, the tills are the synthetic
# terminals the seeds register (plus one number no site holds), and the numbers are hashed at the gateway's edge.
ACTION_APPLICATION = "app-alpenmarkt-stores"
ACTION_RATE_S = 1.0
SITE_TARGETS = {"services": ["pos", "guest_wifi"], "posLatencyMs": 40, "segmentation": "strict"}  # Munich passes; Altona's CPE can't mark 40 ms
APPLICATION_SERVER = {"ipv4Address": "198.51.100.10"}  # the till's payment host (documentation range)
BOOST_DURATIONS = {300: "5 minutes", 3600: "1 hour", 10800: "3 hours"}  # 5 minutes is every profile's own minimum
BOOST_PROFILES = ("QOS_L", "QOS_M", "QOS_S", "QOS_E", "QOS_X")  # QOS_E isn't offered yet; QOS_X is unknown to the layer
STRANGER = "stranger"  # a number no site of the buyer's holds (…905): never disclosed as "someone else's"
ACTION_STEPS = ("order-site", "cancel-site", "list-profiles", "boost-till", "end-session")


def fulfilment_url() -> str:
    return os.environ.get("FULFILMENT_URL", "http://127.0.0.1:8640").rstrip("/")


_layer: dict = {"at": 0.0, "value": None}


def layer_status(get: Http = lambda m, u, b, h: http(m, u, b, h, 2.0), force: bool = False) -> dict:
    """The fulfilment layer up or down, from its own /health (cached briefly), for the card that says it is simulated."""
    if not force and _layer["value"] is not None and time.monotonic() - _layer["at"] < STATUS_CACHE_S:
        return _layer["value"]
    url = fulfilment_url()
    try:
        code, body, _ = get("GET", f"{url}/health", None, {})
        value = {"reachable": code == 200, "url": url, "simulated": bool(body.get("stub"))}
    except OSError as e:
        value = {"reachable": False, "url": url, "simulated": None, "error": type(e).__name__}
    _layer.update(at=time.monotonic(), value=value)
    return value


def action_paths() -> dict:
    from services.answer import sessions, site_orders

    return {"orders": f"/p/site-connectivity{site_orders.BASE}/site-orders",
            "qod": f"/p/quality-on-demand{sessions.BASE[sessions.QOD]}",
            "profiles": f"/p/qos-profiles{sessions.BASE[sessions.PROFILES]}"}


class ActionCaller:
    """Scenario 7's calls, as the presenter acting for Alpenmarkt. One call per step every ACTION_RATE_S."""

    def __init__(self, post: Http = http, clock: Callable[[], float] = time.monotonic, tokens: TokenClient | None = None):
        self._post, self._clock = post, clock
        self.tokens = tokens or TokenClient(PRINCIPAL, answer_url, post=lambda url, body: self._post("POST", url, body, {})[:2])
        self._last: dict[str, float] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _organisation(db) -> str | None:
        return (db["buyers"].find_one({"buyer_id": ACTION_APPLICATION}, {"_id": 0, "organisation_id": 1}) or {}).get("organisation_id")

    def _site(self, db, site: str | None) -> dict | None:
        return db["sites"].find_one({"site_ref": site, "organisation_id": self._organisation(db)}, {"_id": 0}) if site else None

    def _terminal(self, db, till: str | None) -> str | None:
        """The synthetic number of a registered till of the script, or the stranger's (a number no site holds)."""
        from sim.identity import msisdn_hash

        if till == STRANGER:
            return msisdn(906)
        by_hash = {msisdn_hash(msisdn(n)): msisdn(n) for n in (*range(901, 906), 908, 909)}  # 906 is the stranger's
        for site in db["sites"].find({"organisation_id": self._organisation(db)}, {"_id": 0}):
            for d in site.get("devices", []):
                if d["device_ref"] == till and d["msisdn_hash"] in by_hash:
                    return by_hash[d["msisdn_hash"]]
        return None

    def _plan(self, db, step: str, site, till, profile, duration, session, environment: str = "sandbox") -> tuple[str, str, str, dict | None] | str:
        """(product, method, path, body) for a step, or the reason it can't be asked."""
        paths = action_paths()
        if step == "order-site":
            if self._site(db, site) is None:
                return "That isn't one of Alpenmarkt's registered sites."
            return "site-connectivity", "POST", paths["orders"], {"siteRef": site, "targets": SITE_TARGETS}
        if step == "cancel-site":
            order = db["site_orders"].find_one({"application_id": ACTION_APPLICATION, "environment": environment, "site_ref": site,
                                                "state": "ACTIVE"}, {"_id": 0, "site_order_id": 1}) if self._site(db, site) else None
            if order is None:
                return "That site has no active order to cancel."
            return "site-connectivity", "DELETE", f"{paths['orders']}/{order['site_order_id']}", None
        if step == "list-profiles":
            return "qos-profiles", "POST", f"{paths['profiles']}/retrieve-qos-profiles", {}
        if step == "boost-till":
            number = self._terminal(db, till)
            if number is None:
                return "That isn't one of the script's tills."
            if profile not in BOOST_PROFILES or not str(duration).isdigit() or int(duration) not in BOOST_DURATIONS:
                return "Choose a profile and a duration from the lists."
            return "quality-on-demand", "POST", f"{paths['qod']}/sessions", {
                "device": {"phoneNumber": number}, "applicationServer": APPLICATION_SERVER, "qosProfile": profile, "duration": int(duration)}
        mine = db["sessions"].find_one({"session_id": session, "application_id": ACTION_APPLICATION, "environment": environment}, {"_id": 0, "session_id": 1})
        if mine is None:
            return "That isn't one of this application's sessions."
        return "quality-on-demand", "DELETE", f"{paths['qod']}/sessions/{session}", None

    def call(self, db, application_id: str, environment: str, step: str, site: str | None = None, till: str | None = None,
             profile: str | None = None, duration: str | None = None, session: str | None = None) -> dict:
        if application_id != ACTION_APPLICATION:
            return {"ok": False, "reason": "This scenario belongs to Alpenmarkt's store connectivity application."}
        if environment not in ("sandbox", "production"):
            return {"ok": False, "reason": "Scenario 7 runs in sandbox or production: its products are not offered for preproduction testing."}
        if step not in ACTION_STEPS:
            return {"ok": False, "reason": f"Unknown step {step!r}."}
        plan = self._plan(db, step, site, till, profile, duration, session, environment)
        if isinstance(plan, str):
            return {"ok": False, "reason": plan}
        product_id, method, path, body = plan
        product = db["products"].find_one({"product_id": product_id}, {"_id": 0, "purpose": 1})
        if product is None:
            return {"ok": False, "reason": "The gateway's catalog doesn't hold this action product (run make seed)."}
        with self._lock:
            now = self._clock()
            wait = ACTION_RATE_S - (now - self._last.get(step, -ACTION_RATE_S))
            if wait > 0:
                return {"ok": False, "reason": f"Just called. Call again in {wait:.0f} s.", "retry_in_s": round(wait, 1)}
            self._last[step] = now
        headers = {"X-Environment": environment, "x-correlator": f"console-{uuid.uuid4().hex[:12]}"}
        request = {"method": method, "path": path, "headers": dict(headers), "body": body}
        try:
            token, label = self.tokens.token(application_id, environment, product["purpose"])
            request["headers"] = {"Authorization": f"Bearer <{label}>", **headers}  # never the token itself
            status, response, out = self._post(method, answer_url() + path, body, {"Authorization": f"Bearer {token}", **headers})
        except TokenUnavailable as e:
            with self._lock:
                self._last.pop(step, None)
            return {"ok": False, "reason": f"{e} Nothing was called and nothing was recorded."}
        except OSError as e:
            with self._lock:
                self._last.pop(step, None)
            return {"ok": False, "unreachable": True, "request": request,
                    "reason": f"The answer service is not reachable at {answer_url()} ({type(e).__name__}). Nothing was "
                              f"called and nothing was recorded."}
        return {"ok": True, "step": step, "product_id": product_id, "request": request, "status": status, "response": response,
                "receipt_id": out.get("x-receipt-id"), "correlator": out.get("x-correlator"),
                "timings": server_timing(out.get("server-timing"))}

    def refresh_expired(self, db, application_id: str, environment: str, now) -> int:
        """Ask about each active session whose duration has passed: the layer answers, and the gateway ends it as it
        answers, with its own receipt. Returns how many were asked. The answer service's
        sweeper ends an expiry within 30 s anyway; this keeps a page read from waiting for the next pass (the conditional
        end makes one receipt whichever asks first)."""
        if application_id != ACTION_APPLICATION or environment not in ("sandbox", "production"):
            return 0
        due = list(db["sessions"].find({"application_id": application_id, "environment": environment, "state": "ACTIVE",
                                        "expires_at": {"$lte": now}}, {"_id": 0, "session_id": 1}).limit(5))
        product = db["products"].find_one({"product_id": "quality-on-demand"}, {"_id": 0, "purpose": 1})
        if not due or product is None:
            return 0
        asked, paths = 0, action_paths()
        try:
            token, _ = self.tokens.token(application_id, environment, product["purpose"])
            for s in due:
                self._post("GET", f"{answer_url()}{paths['qod']}/sessions/{s['session_id']}", None,
                           {"Authorization": f"Bearer {token}", "X-Environment": environment})
                asked += 1
        except (TokenUnavailable, OSError):
            pass  # a layer or service that doesn't answer leaves the session as it is: the next read asks again
        return asked
