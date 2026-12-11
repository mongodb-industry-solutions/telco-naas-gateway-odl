"""The fulfilment layer's client (a request-time source, for an action): the gateway's calls to
the layer that decides whether a site's connectivity can be delivered (contracts/fulfilment/v0/).

  POST {FULFILMENT_URL}/intents · GET /intents/{id} · POST /intents/{id}/feasibility | plan | activation | cancellation

`FULFILMENT_URL` names the fulfilment layer in use: the IBN network-automation platform's adapter, or the deterministic
fulfilment layer for local runs (services/fulfilment_stub, the default), never different code. The gateway calls the layer's tools and never an agent: admission is deterministic and the layer's.

Defensive, like any request-time source call, with one difference for an action: **a call that changes the layer's state is
never retried** (a second `submit` could open a second intent); only the read is. A timeout is 2 s. After the layer
fails to answer (refused, reset, timed out) calls fail fast for UNREACHABLE_S instead of each trying again, so a dead
layer can't queue the gateway's other calls behind it (a source that is down must not slow every call). Every response is validated against
the interface's own schemas before anything is read from it: one that doesn't comply is FAILED, never a guess. A layer's
refusal that follows the contract (404, 409 with a Problem body) is RESPONDED: the layer answered.
"""

from __future__ import annotations

import json
import os
import socket
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cache

import yaml

from services.answer import contract
from services.answer.adapters.fiber_availability import SourceResult, urllib_http
from sim.kafka import REPO_ROOT

DEFAULT_URL = "http://127.0.0.1:8640"  # the deterministic fulfilment layer for local runs (make fulfilment-stub)
TIMEOUT_S = 2.0
UNREACHABLE_S = 15.0
RETRY_STATUSES = (502, 503, 504)
SPEC_PATH = REPO_ROOT / "contracts" / "fulfilment" / "v0" / "fulfilment.yaml"
# the interface's target names and how the gateway's contract spells them
UNMET = {"site": "site", "segmentation": "segmentation", "pos_latency_ms": "posLatencyMs",
         "availability_pct": "availabilityPct", "capacity": "capacity"}

Http = Callable[[str, str, dict, bytes | None, float], tuple[int, bytes]]


def base_url() -> str:
    return os.environ.get("FULFILMENT_URL", DEFAULT_URL).rstrip("/")


def layer_name() -> str:
    """What the receipt says decided: `simulated` (the local deterministic layer), or `ibn` when FULFILMENT_LAYER says so."""
    return os.environ.get("FULFILMENT_LAYER", "simulated")


@cache
def spec() -> contract.Spec:
    return contract.Spec(yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8")))


def intent_request(site_name: str, targets: dict, request_ref: str) -> dict:
    """The interface's IntentRequest from a stored order's targets (snake case → the interface's camel case)."""
    t = {k: targets[s] for k, s in (("posLatencyMs", "pos_latency_ms"), ("availabilityPct", "availability_pct"),
                                    ("segmentation", "segmentation"), ("kioskCount", "kiosk_count")) if targets.get(s) is not None}
    return {"siteName": site_name, "services": list(targets.get("services") or []), "targets": t, "requestRef": request_ref}


def unmet_targets(reasons: list[dict]) -> list[str]:
    """The buyer's own target names the layer's reasons concern, in order and once each: the declared outcome. The
    reasons themselves name inventory and never leave."""
    out: list[str] = []
    for r in reasons:
        name = UNMET.get(r.get("target"))
        if name and name not in out:
            out.append(name)
    return out


@dataclass
class FulfilmentClient:
    """One client per answer service: it remembers when the layer last failed to answer."""
    url: Callable[[], str] = base_url
    http: Http = urllib_http
    timeout_s: float = TIMEOUT_S
    clock: Callable[[], float] = time.monotonic
    _down_until: float = field(default=0.0, repr=False)

    def unreachable(self) -> str | None:
        left = self._down_until - self.clock()
        return f"the fulfilment layer didn't answer moments ago: not asked again for {left:.0f} s" if left > 0 else None

    def call(self, method: str, path: str, body: dict | None, trace_id: str, schema: str, retry: bool = False) -> SourceResult:
        """One call to the layer. `schema` names the interface schema a 2xx answer must comply with; `retry` allows one
        more attempt on a transport failure (reads only)."""
        start, attempts = self.clock(), 0
        if why := self.unreachable():
            return self._done(start, "FAILED", None, 0, why)
        raw_body = json.dumps(body).encode() if body is not None else None
        headers = {"Accept": "application/json", "X-Trace-ID": trace_id, **({"Content-Type": "application/json"} if body is not None else {})}
        while True:
            attempts += 1
            try:
                status, raw = self.http(method, self.url() + path, headers, raw_body, self.timeout_s)
            except (TimeoutError, socket.timeout) as e:
                if retry and attempts < 2:
                    continue
                return self._failed(start, "TIMEOUT", attempts, f"no answer within {self.timeout_s:g} s ({type(e).__name__})")
            except OSError as e:  # refused or reset: the layer isn't there
                if retry and attempts < 2:
                    continue
                return self._failed(start, "FAILED", attempts, f"the layer didn't answer: {type(e).__name__}")
            if status in RETRY_STATUSES and retry and attempts < 2:
                continue
            try:
                doc = json.loads(raw)
            except ValueError:
                return self._done(start, "FAILED", status, attempts, "the layer's answer isn't JSON")
            name = schema if 200 <= status < 300 else "Problem"
            if status >= 500 or not spec().complies(doc, name):
                detail = f"the layer answered HTTP {status}" if status >= 500 else f"the layer's answer doesn't comply with {name}"
                return self._done(start, "FAILED", status, attempts, detail)
            return self._done(start, "RESPONDED", status, attempts, None, doc)

    def _failed(self, start: float, state: str, attempts: int, error: str) -> SourceResult:
        self._down_until = self.clock() + UNREACHABLE_S
        return self._done(start, state, None, attempts, error)

    def _done(self, start: float, state: str, status: int | None, attempts: int, error: str | None,
              body: dict | None = None) -> SourceResult:
        return SourceResult(state, status, max(0, round((self.clock() - start) * 1000)), attempts, error, body)

    # the interface's operations, one per IBN tool
    def submit(self, request: dict, trace_id: str) -> SourceResult:
        return self.call("POST", "/intents", request, trace_id, "Intent")

    def feasibility(self, intent_id: str, trace_id: str) -> SourceResult:
        return self.call("POST", f"/intents/{intent_id}/feasibility", None, trace_id, "Feasibility")

    def plan(self, intent_id: str, trace_id: str) -> SourceResult:
        return self.call("POST", f"/intents/{intent_id}/plan", None, trace_id, "Plan")

    def activation(self, intent_id: str, trace_id: str) -> SourceResult:
        return self.call("POST", f"/intents/{intent_id}/activation", None, trace_id, "Intent")

    def cancellation(self, intent_id: str, reason: str, trace_id: str) -> SourceResult:
        return self.call("POST", f"/intents/{intent_id}/cancellation", {"reason": reason}, trace_id, "Intent")

    # The layer's profiles, and a per-device priority overlay on an active intent
    def profiles(self, trace_id: str) -> SourceResult:
        return self.call("GET", "/qos-profiles", None, trace_id, "QosProfiles", retry=True)

    def overlay(self, intent_id: str, request: dict, trace_id: str) -> SourceResult:
        return self.call("POST", f"/intents/{intent_id}/overlays", request, trace_id, "Overlay")

    def overlay_state(self, overlay_id: str, trace_id: str) -> SourceResult:
        return self.call("GET", f"/overlays/{overlay_id}", None, trace_id, "Overlay", retry=True)

    def overlay_cancellation(self, overlay_id: str, reason: str, trace_id: str) -> SourceResult:
        return self.call("POST", f"/overlays/{overlay_id}/cancellation", {"reason": reason}, trace_id, "Overlay")
