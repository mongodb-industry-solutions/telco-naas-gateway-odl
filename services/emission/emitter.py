"""The emission service: a fact arrives, and every subscription to it is governed and delivered, with
one receipt per delivery.

Product-driven. The families watched are those a push product's `fields` read; matching, the checks, the event's
`type`, its extension fields, its marking and its price all come from the product. Nothing here names a family or an
API: a new push product is a catalog entry and its contract (a test adds one).

Per arrival (an entry whose event_id the change's pre-image lacks; the lag observer's `arrivals`), per subscription
on that subscriber whose product reads the family, in the entry's environment (none: sandbox):

  1 delivery     one `deliveries` document, idempotency_key = source_event_id + subscription_id, unique: a replay or
                 a restart never creates a second delivery
  2 EVALUATING   grant valid now, legal basis for the product's purpose granted, quota: any failure is
                 SUPPRESSED_AUTHORIZATION, with the reason on the receipt, never billed
  3 the hold     the consent feed beyond its objective while the record says granted: HELD_FRESHNESS. Governance,
                 not a buyer option: re-evaluated when the feed is current (HELD_FRESHNESS → EVALUATING →
                 DISPATCHED | SUPPRESSED_AUTHORIZATION, re-reading the record); bounded (HOLD_BOUND_S, then surfaced as
                 an exception, still held); never delivered unauthorized
  4 DISPATCHED   the CloudEvent POSTed to the callback: 2xx ACKNOWLEDGED; 5xx or no answer FAILED_RETRYABLE →
                 RETRY_n on RETRY_SCHEDULE_S → EXHAUSTED → DEAD_LETTER; 410 ends the subscription; other 4xx DEAD_LETTER
  5 receipt      one, at the terminal state (receipts.schema.json, kind delivery), never updated

A push always delivers (deliver_marked): the event's `time` is the source time, so lateness is visible; the receipt
carries readiness, `late` and `held_ms`; a premium event carries dataStatus (CURRENT, or STALE with watermarkAgeMs).

Subscription lifecycle: max events reached, expiry and deletion end a subscription; the sweeper sends the CAMARA
subscription-ended event (recorded on the subscription, no receipt: not a product delivery).

Callbacks: with `sink_base` (PARTNER_SINK_URL) every callback goes to the simulated partner sink, at the declared
URL's path; the receipt records the declared URL.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from pymongo.errors import DuplicateKeyError

from services.answer import contract
from services.answer import readiness as ready
from services.answer.adapters.values import extension_values, standard_push_values
from services.answer.app import data_status, entitlement_note, rating, take_quota, utc, write_receipt
from services.answer.subscriptions import subscription_types, type_for
from services.governance import entitlement as entitlements
from services.governance import legal_basis
from sim.identity import number_for_hash
from services.lag_observer.observer import arrivals, state_arrivals

NAME = "emission"
DELIVERIES, SUBSCRIPTIONS, OFFSETS = "deliveries", "subscriptions", "stream_offsets"
RETRY_SCHEDULE_S = (1, 5, 30)  # the retry policy: {schedule_s: [1, 5, 30], max: 3}
HOLD_BOUND_S = 300
TIMEOUT_S = 5.0
TERMINAL = ("ACKNOWLEDGED", "SUPPRESSED_AUTHORIZATION", "DEAD_LETTER")
# a push product is watched when its status is open in some environment (entitlements.OPEN); each delivery is
# then entitled at that moment, in its own environment, by the same rule as an answer
ACTIVE_PRODUCT = tuple(dict.fromkeys(s for statuses in entitlements.OPEN.values() for s in statuses))
REF_TTL_S = 2.0  # the catalog, buyers and grants are read live within this; subscriptions and records always fresh
FAN_OUT_WORKERS = 8

# (url, CloudEvent, headers) -> HTTP status, or None when nothing answered (timeout, refused)
Post = Callable[[str, dict, dict], int | None]


def http_post(timeout_s: float = TIMEOUT_S) -> Post:
    def post(url: str, event: dict, headers: dict) -> int | None:
        req = urllib.request.Request(url, data=json.dumps(event).encode(), method="POST",
                                     headers={"Content-Type": "application/cloudevents+json", **headers})
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code
        except OSError:
            return None
    return post


def iso(ts: datetime) -> str:
    return utc(ts).astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def families(product: dict) -> set[str]:
    """The families a product reads: its fields' first segment, `as_of.<family>` read as that family."""
    out = set()
    for f in product.get("fields", []):
        head, _, rest = f.partition(".")
        out.add(rest if head == "as_of" else head)
    return out


def family_arrivals(pre: dict, post: dict, family: str) -> list[dict]:
    """The entries that arrived in a family: an array family's new entries, a current-state family's new state (roaming:
    one entry normalised to {ts, event_id, via}, as the lag observer sees it). An insert has no pre-image: not handled."""
    if isinstance(post.get(family), dict) or isinstance(pre.get(family), dict):
        return [e for f, e in state_arrivals(pre, post) if f == family]
    return arrivals(pre, post, family)[0]


def ended_type(event_type: str) -> str:
    """org.camaraproject.<api>.v0.swapped → org.camaraproject.<api>.v0.subscription-ended"""
    return event_type.rsplit(".", 1)[0] + ".subscription-ended"


def target(url: str, sink_base: str | None) -> str:
    if not sink_base:
        return url
    parts = urlsplit(url)
    return sink_base.rstrip("/") + (parts.path or "/") + (f"?{parts.query}" if parts.query else "")


class Emission:
    def __init__(self, db, workspace: Callable[[], dict], post: Post,
                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
                 sink_base: str | None = None, hold_bound_s: float = HOLD_BOUND_S, workers: int = FAN_OUT_WORKERS):
        self.db, self.workspace, self.post, self.clock = db, workspace, post, clock
        self.sink_base, self.hold_bound_s, self.workers = sink_base, hold_bound_s, workers
        self.lock = threading.RLock()  # the change stream and the sweeper take turns
        self._cache: dict = {}

    def ensure_indexes(self) -> None:
        d = self.db[DELIVERIES]
        d.create_index("idempotency_key", unique=True, name="idempotency_key_unique")
        d.create_index("delivery_id", unique=True, name="delivery_id_unique")
        d.create_index([("state", 1), ("next_attempt_at", 1)], name="state_next_attempt")
        d.create_index([("application_id", 1), ("environment", 1), ("created_at", -1)], name="application_environment_created")
        d.create_index([("subscriber_id", 1), ("created_at", -1)], name="subscriber_created")

    # -- reference data: the catalog, read live within REF_TTL_S ------------------------------------------------

    def _cached(self, key, load):
        hit = self._cache.get(key)
        if hit and hit[0] > time.monotonic():
            return hit[1]
        value = load()
        self._cache[key] = (time.monotonic() + REF_TTL_S, value)
        return value

    def push_products(self) -> dict[str, dict]:
        return self._cached(("products", "push"), lambda: {
            p["product_id"]: p for p in self.db["products"].find({"delivery": "push"}, {"_id": 0})
            if p.get("status") in ACTIVE_PRODUCT and p.get("event_type")})

    def product(self, product_id: str) -> dict:
        return self._cached(("product", product_id), lambda: self.db["products"].find_one({"product_id": product_id}, {"_id": 0}))

    def dependencies(self, product: dict) -> list[dict]:
        ids = tuple(product.get("source_dependencies", []))
        return self._cached(("deps", ids), lambda: list(self.db["source_dependencies"].find({"dependency_id": {"$in": list(ids)}}, {"_id": 0})))

    def application(self, application_id: str) -> dict:
        return self._cached(("buyer", application_id), lambda: self.db["buyers"].find_one({"buyer_id": application_id}, {"_id": 0}) or {})

    def grant(self, delivery: dict, now: datetime) -> entitlements.Entitlement:
        """The delivery's entitlement now: status × environment, an explicit grant or an implicit one."""
        key = ("grant", delivery["application_id"], delivery["product_id"], delivery["environment"])
        product = self.product(delivery["product_id"])
        return self._cached(key, lambda: entitlements.entitle(self.db, product, delivery["application_id"], delivery["environment"], now))

    def context(self, delivery: dict) -> dict:
        """What a delivery's decision reads: the subscription and the record fresh, the catalog within REF_TTL_S."""
        return {"sub": self.db[SUBSCRIPTIONS].find_one({"subscription_id": delivery["subscription_id"]}, {"_id": 0}),
                "product": self.product(delivery["product_id"]),
                "record": self.db["subscriber_facts"].find_one({"_id": delivery["subscriber_id"]}),
                "application": self.application(delivery["application_id"])}

    # -- arrivals ------------------------------------------------------------------------------------------------

    def handle(self, change: dict) -> list[str]:
        """One change event on subscriber_facts; returns the lines to print."""
        pre, post = change.get("fullDocumentBeforeChange"), change.get("fullDocument")
        if pre is None or post is None:
            return [f"SKIP    images unavailable for {change.get('documentKey')}: arrivals in this change are not emitted"]
        with self.lock:
            products = self.push_products()
            lines, created = [], []
            for family in sorted({f for p in products.values() for f in families(p)}):
                readers = [p for p in products.values() if family in families(p)]
                for entry in family_arrivals(pre, post, family):
                    found, said = self.fan_out(post, pre, family, entry, readers)
                    created += found
                    lines += said
            if len(created) <= 1 or self.workers <= 1:
                for d in created:
                    lines += self.evaluate(d)
            else:  # each subscription is independent: governed and delivered side by side
                with ThreadPoolExecutor(max_workers=min(self.workers, len(created))) as pool:
                    for said in pool.map(self.evaluate, created):
                        lines += said
            return lines

    def fan_out(self, record: dict, pre: dict, family: str, entry: dict, products: list[dict]) -> tuple[list[dict], list[str]]:
        now = self.clock()
        environment = entry.get("environment", "sandbox")  # entries merged before environments existed carry none: sandbox
        late = (previous := (pre.get("as_of") or {}).get(family)) is not None and utc(entry["ts"]) < utc(previous)
        subs = self.db[SUBSCRIPTIONS].find({"subscriber_id": record["_id"], "status": "active", "environment": environment,
                                            "product_id": {"$in": [p["product_id"] for p in products]}}, {"_id": 0})
        created, lines = [], []
        for sub in subs:
            product = next(p for p in products if p["product_id"] == sub["product_id"])
            event_type = type_for(product, family)  # the type that names this change
            if event_type is None or event_type not in subscription_types(sub):
                continue  # the application did not ask for this type: nothing is sent, nothing is receipted
            if sub.get("expires") and utc(sub["expires"]) <= now:
                continue  # the sweeper ends it
            if sub.get("max_events") and sub.get("events_sent", 0) >= sub["max_events"]:
                continue
            delivery = {
                "delivery_id": f"dlv-{uuid.uuid4().hex[:20]}", "source_event_id": entry["event_id"],
                "subscription_id": sub["subscription_id"], "product_id": sub["product_id"], "subscriber_id": record["_id"],
                "application_id": sub["application_id"], "partner_id": sub.get("partner_id"), "callback": sub["callback"],
                "environment": environment, "family": family, "event_type": event_type, "event_time": utc(entry["ts"]), "late": late,
                "entry": entry, "state": "EVALUATING", "attempts": [],
                "retry_policy": {"schedule_s": list(RETRY_SCHEDULE_S), "max": len(RETRY_SCHEDULE_S)},
                "idempotency_key": f"{entry['event_id']}+{sub['subscription_id']}", "created_at": now, "updated_at": now,
                "history": [{"state": "EVALUATING", "at": now}],
            }
            delivery = {k: v for k, v in delivery.items() if v is not None}
            try:
                self.db[DELIVERIES].insert_one(delivery)
            except DuplicateKeyError:
                lines.append(f"already  {delivery['idempotency_key']}: a replay or a restart; no second delivery")
                continue
            created.append(delivery)
        return created, lines

    # -- governance ----------------------------------------------------------------------------------------------

    def _move(self, delivery: dict, states: list[str], now: datetime, push: dict | None = None, unset: tuple = (), **fields) -> None:
        """State transitions, in one update (the receipt, when there is one, is already written)."""
        delivery["state"], delivery["updated_at"] = states[-1], now
        delivery.setdefault("history", []).extend({"state": s, "at": now} for s in states)
        delivery.update(fields)
        for k in unset:
            delivery.pop(k, None)
        update = {"$set": {"state": states[-1], "updated_at": now, **fields},
                  "$push": {"history": {"$each": [{"state": s, "at": now} for s in states]}, **(push or {})}}
        if unset:
            update["$unset"] = {k: "" for k in unset}
        self.db[DELIVERIES].update_one({"delivery_id": delivery["delivery_id"]}, update)

    def evaluate(self, delivery: dict) -> list[str]:
        """EVALUATING: the checks at this moment, re-reading the subscription and the record. Suppress, hold, or dispatch."""
        now = self.clock()
        ctx = self.context(delivery)
        sub, product, record = ctx["sub"], ctx["product"], ctx["record"]
        by_dep = ready.marks(self.dependencies(product), self.workspace(), now)
        decision = {"by_dep": by_dep, "reasons": []}
        ent = self.grant(delivery, now) if sub and sub.get("status") == "active" else None  # ended while it waited: not entitled
        grant = ent.grant if ent else None
        ctx["grant"] = grant
        basis = ((record or {}).get("legal_basis") or {}).get(product["purpose"])
        if grant is None:
            decision["reasons"] = ["ENTITLEMENT"]
        elif ent.whitelist and not entitlements.whitelisted(self.db, ((record or {}).get("identifiers") or {}).get("msisdn_hash")):
            decision["grant_id"] = grant["grant_id"]
            decision["reasons"] = ["LINE_NOT_WHITELISTED"]  # the number rule
        else:
            decision["grant_id"] = grant["grant_id"]
            if record is not None:  # the step was reached, so the receipt names the entry it relied on
                decision["legal_basis"] = legal_basis.receipt_fields(basis)
            if basis is None or basis.get("status") != "granted":
                decision["reasons"] = ["LEGAL_BASIS"]  # withdrawn or expired: suppressed, whatever the feed's state
            elif ready.authorization(by_dep):
                if delivery["state"] != "HELD_FRESHNESS":
                    self._move(delivery, ["HELD_FRESHNESS"], now, held_since=delivery.get("held_since", now))
                return [f"held     {delivery['delivery_id']} {delivery['application_id']}: the consent feed is beyond its objective; "
                        f"re-evaluated when it is current"]
            elif not take_quota(self.db, grant, now)[0]:
                decision["reasons"] = ["QUOTA"]
        if decision["reasons"]:
            self.finish(delivery, ctx, decision, {"state": "NOT_ATTEMPTED"}, ["SUPPRESSED_AUTHORIZATION"], executed=False)
            return [f"suppressed {delivery['delivery_id']} {delivery['application_id']} [{', '.join(decision['reasons'])}]: unbilled"]
        return self.dispatch(delivery, ctx, decision)

    # -- the event -----------------------------------------------------------------------------------------------

    def receipt_id(self, delivery: dict) -> str:
        return "rcpt-" + delivery["delivery_id"].removeprefix("dlv-")

    def event(self, delivery: dict, sub: dict, product: dict, record: dict, facts: dict) -> dict:
        """The CloudEvent: the product's type, the source time, and only what its fields and extension_fields allow."""
        data = {"subscriptionId": sub["subscription_id"]}
        # CAMARA's optional data.phoneNumber: the number the subscription is about, from the synthetic estate; the bank can
        # also tell by subscriptionId, so none is sent for a hash outside the estate
        number = number_for_hash(((record or {}).get("identifiers") or {}).get("msisdn_hash"))
        if number:
            data["phoneNumber"] = number
        if product.get("contract_mode") != "extension":
            # the standard subscription is the standard request answer pushed: its fields beside the subscriptionId
            data.update(standard_push_values(product, record, delivery["family"], self.clock()))
        if product.get("contract_mode") == "extension":
            # the same read as the pull answer: the record, through the one shared rule (adapters/values.py)
            values = extension_values(product, record, delivery.get("entry") or {}, self.receipt_id(delivery), facts,
                                      delivery["family"], now=self.clock())
            data.update({name: value for name, value in values.items() if value is not None})
        return {"id": delivery["delivery_id"], "source": contract.subscriptions_root(product) or f"/p/{product['product_id']}",
                "type": delivery.get("event_type") or product["event_type"], "specversion": "1.0", "datacontenttype": "application/json",
                "time": iso(delivery["event_time"]), "data": data}

    def dispatch(self, delivery: dict, ctx: dict, decision: dict) -> list[str]:
        now = self.clock()
        facts = ready.facts(ctx["product"], decision["by_dep"])
        decision["facts"] = facts
        event = self.event(delivery, ctx["sub"], ctx["product"], ctx["record"], facts)
        self._move(delivery, ["DISPATCHED"], now, event=event, decision=decision)  # durable before the callback
        sub = ctx["sub"]
        self.db[SUBSCRIPTIONS].update_one({"subscription_id": sub["subscription_id"]}, {"$inc": {"events_sent": 1}})
        if sub.get("max_events") and sub.get("events_sent", 0) + 1 >= sub["max_events"]:
            self.db[SUBSCRIPTIONS].update_one({"subscription_id": sub["subscription_id"], "status": "active"},
                                              {"$set": {"status": "expired", "ended": {"reason": "MAX_EVENTS_REACHED", "at": now}}})
        return self.attempt(delivery, ctx)

    def attempt(self, delivery: dict, ctx: dict | None = None) -> list[str]:
        """One transport attempt of the dispatched event; the event is resent unchanged."""
        now = self.clock()
        ctx = ctx or self.context(delivery)
        headers = {}
        if (cred := (ctx["sub"] or {}).get("sink_credential")):
            headers["Authorization"] = f"Bearer {cred['access_token']}"
        status = self.post(target(delivery["callback"]["url"], self.sink_base), delivery["event"], headers)
        n = len(delivery.get("attempts", [])) + 1
        outcome = ("ACKNOWLEDGED" if status is not None and 200 <= status < 300 else
                   "TIMEOUT" if status is None else "GONE" if status == 410 else
                   "FAILED_RETRYABLE" if status >= 500 or status == 429 else "REJECTED")
        a = {"n": n, "at": now, "outcome": outcome, "http_status": status}
        label = f"{delivery['delivery_id']} {delivery['application_id']} attempt {n} → {status if status is not None else 'no answer'}"
        if outcome == "ACKNOWLEDGED":
            self.finish(delivery, ctx, delivery["decision"], None, ["ACKNOWLEDGED"], executed=True, acked=True, attempt=a)
            return [f"acknowledged {label}"]
        if outcome in ("FAILED_RETRYABLE", "TIMEOUT") and n <= len(RETRY_SCHEDULE_S):
            due = now + timedelta(seconds=RETRY_SCHEDULE_S[n - 1])
            delivery.setdefault("attempts", []).append(a)
            self._move(delivery, (["FAILED_RETRYABLE"] if n == 1 else []) + [f"RETRY_{n}"], now,
                       push={"attempts": a}, next_attempt_at=due)
            return [f"retrying {label}; RETRY_{n} at {iso(due)}"]
        if outcome == "GONE":
            self.db[SUBSCRIPTIONS].update_one({"subscription_id": delivery["subscription_id"], "status": "active"}, {"$set": {
                "status": "terminated",
                "ended": {"reason": "NETWORK_TERMINATED", "at": now, "notified": {"at": now, "skipped": "the callback answered 410 Gone"}}}})
        states = (["EXHAUSTED"] if outcome in ("FAILED_RETRYABLE", "TIMEOUT") else []) + ["DEAD_LETTER"]
        self.finish(delivery, ctx, delivery["decision"], None, states, executed=True, acked=False, attempt=a)
        return [f"dead letter {label}"]

    # -- the receipt ---------------------------------------------------------------------------------------------

    def finish(self, delivery: dict, ctx: dict, decision: dict, transport: dict | None, states: list[str],
               executed: bool, acked: bool = False, attempt: dict | None = None) -> None:
        """The delivery's one receipt, then its terminal state and receipt_id in one update: a reader never sees a
        terminal delivery without its receipt."""
        now = self.clock()
        product, record, application = ctx["product"], ctx["record"], ctx["application"]
        grant = ctx.get("grant") or (self.db["grants"].find_one({"grant_id": decision.get("grant_id")}, {"_id": 0})
                                     if decision.get("grant_id") else None)
        if attempt is not None:
            delivery.setdefault("attempts", []).append(attempt)
        if transport is None:
            last = delivery["attempts"][-1]
            transport = {"state": "CALLBACK_ACKED" if acked else "TIMEOUT" if last["http_status"] is None else "CALLBACK_FAILED",
                         "http_status": last["http_status"], "error_code": None, "attempt": last["n"]}
        by_dep = decision["by_dep"]
        facts = decision.get("facts") or ready.facts(product, by_dep)
        held = delivery.get("held_since")
        readiness = {k: v for k, v in facts.items() if k in ("state", "watermark_age_ms", "objective_ms")}
        readiness.update({"dependencies": by_dep, "late": bool(delivery.get("late"))})
        if held:
            readiness["held_ms"] = max(0, round((utc(delivery.get("evaluated_at") or now) - utc(held)).total_seconds() * 1000))
        fams = families(product) | {"legal_basis"}
        as_of = {f: utc(v) for f, v in ((record or {}).get("as_of") or {}).items() if f in fams and v}
        merged = {f: utc(v) for f, v in ((record or {}).get("merge_time") or {}).items() if f in fams and v}
        if as_of:
            readiness["as_of"] = as_of
        family = delivery["family"]
        if merged.get(family) and as_of.get(family) and not delivery.get("late"):
            readiness["source_lag_ms"] = round((merged[family] - as_of[family]).total_seconds() * 1000)  # signed, never clamped
        decision_state = "DENY" if decision["reasons"] else "PERMIT"
        result = "EXECUTED" if executed else "NOT_EXECUTED"
        rate = rating(product, grant, delivery["environment"], decision_state, result)
        if rate["state"] == "RATED" and not acked:
            rate = {**{k: v for k, v in rate.items() if k in ("unit", "rating_profile")},
                    "state": "NOT_RATED", "reason": "not acknowledged: billed per acknowledged delivery"}
        event = delivery.get("event")
        receipt = {
            "receipt_id": self.receipt_id(delivery), "kind": "delivery", "ts": now, "environment": delivery["environment"],
            "delivery_id": delivery["delivery_id"], "source_event_id": delivery["source_event_id"],
            "subscription_id": delivery["subscription_id"], "organisation_id": application.get("organisation_id"),
            "partner_id": delivery.get("partner_id"), "application_id": delivery["application_id"],
            "route": application.get("route"), "attribution_basis": application.get("attribution_basis"),
            "grant_id": decision.get("grant_id"),
            "entitlement": entitlement_note(ctx["grant"]) if ctx.get("grant") and decision.get("grant_id") else None,
            "product_id": product["product_id"], "product_name": product.get("name"),
            "product_line": product.get("product_line"), "caller": "network", "api_version": product["api_version"],
            "release_id": (product.get("release") or {}).get("release_id"), "contract_mode": product.get("contract_mode"),
            "tier_delivered": product.get("tier"), "purpose": product.get("purpose"),
            **decision.get("legal_basis", {}),
            "coverage": "full" if executed else "none",
            "authorization": {"decision": decision_state, "reasons": decision["reasons"]},
            "readiness": readiness,
            "result": {"state": result, **({"answer_snapshot": event} if event and executed else {}),
                       **({"data_status": data_status(facts)} if executed and product.get("contract_mode") == "extension" else {})},
            "transport": {**transport, "correlation_id": delivery["delivery_id"]},
            "rating": rate, "facts_as_of": as_of or None, "merge_time": merged or None,
            "sources_read": list(product.get("source_dependencies", [])),
            "subscriber_ref": ((record or {}).get("identifiers") or {}).get("msisdn_hash"), "outcome_ref": None,
        }
        write_receipt(self.db, {k: v for k, v in receipt.items() if v is not None or k == "outcome_ref"})
        self._move(delivery, states, now, push={"attempts": attempt} if attempt is not None else None,
                   unset=("next_attempt_at",) if delivery.get("next_attempt_at") else (), receipt_id=receipt["receipt_id"])

    # -- the sweeper ---------------------------------------------------------------------------------------------

    def tick(self) -> list[str]:
        """Every second: held deliveries re-evaluated, retries due, expiries, and subscription-ended notifications."""
        with self.lock:
            now, lines = self.clock(), []
            for d in self.db[DELIVERIES].find({"state": "HELD_FRESHNESS"}, {"_id": 0}):
                lines += self._reconsider(d, now)
            for d in self.db[DELIVERIES].find({"next_attempt_at": {"$lte": now}}, {"_id": 0}):
                if d["state"].startswith("RETRY_"):
                    lines += self.attempt(d)
            for s in self.db[SUBSCRIPTIONS].find({"status": "active", "expires": {"$lte": now}}, {"_id": 0}):
                self.db[SUBSCRIPTIONS].update_one({"subscription_id": s["subscription_id"], "status": "active"},
                                                  {"$set": {"status": "expired", "ended": {"reason": "SUBSCRIPTION_EXPIRED", "at": now}}})
            for s in self.db[SUBSCRIPTIONS].find({"ended": {"$exists": True}, "ended.notified": {"$exists": False}}, {"_id": 0}):
                lines += self._notify_ended(s, now)
            return lines

    def _reconsider(self, delivery: dict, now: datetime) -> list[str]:
        product = self.product(delivery["product_id"])
        if ready.authorization(ready.marks(self.dependencies(product), self.workspace(), now)):
            if (now - utc(delivery["held_since"])).total_seconds() > self.hold_bound_s and not delivery.get("hold_exceeded_at"):
                self.db[DELIVERIES].update_one({"delivery_id": delivery["delivery_id"]}, {"$set": {"hold_exceeded_at": now}})
                return [f"hold over its bound {delivery['delivery_id']}: surfaced as an exception; still held, never delivered unauthorized"]
            return []
        self._move(delivery, ["EVALUATING"], now, evaluated_at=now)  # a re-evaluation, not a transport retry
        return self.evaluate(delivery)

    def _notify_ended(self, sub: dict, now: datetime) -> list[str]:
        event = {"id": f"end-{uuid.uuid4().hex[:16]}", "source": f"/p/{sub['product_id']}", "type": ended_type(sub["event_type"]),
                 "specversion": "1.0", "datacontenttype": "application/json", "time": iso(sub["ended"]["at"]),
                 "data": {"subscriptionId": sub["subscription_id"], "terminationReason": sub["ended"]["reason"]}}
        headers = {"Authorization": f"Bearer {sub['sink_credential']['access_token']}"} if sub.get("sink_credential") else {}
        status = self.post(target(sub["callback"]["url"], self.sink_base), event, headers)
        self.db[SUBSCRIPTIONS].update_one({"subscription_id": sub["subscription_id"]},
                                          {"$set": {"ended.notified": {"at": now, "http_status": status}}})
        return [f"ended    {sub['subscription_id']} {sub['ended']['reason']}: subscription-ended → {status}"]
