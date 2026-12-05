"""A deterministic fulfilment layer for local runs, simulated over its own synthetic inventory, with IBN's intent
lifecycle and reasons, behind the interface in contracts/fulfilment/v0/.

  POST /intents                           submit_intent       a site by name, services, targets  → 201 Intent (submitted)
  GET  /intents/{id}                      get_intent
  POST /intents/{id}/feasibility          check_feasibility   deterministic, against the inventory below
  POST /intents/{id}/plan                 propose_plan        a feasible intent → planned, with a plan reference
  POST /intents/{id}/activation           activate_plan       planned (or feasible: planned first, as IBN does) → active
  POST /intents/{id}/cancellation         cancel_intent
  GET  /qos-profiles                      the profiles the layer publishes
  POST /intents/{id}/overlays             a per-device priority overlay on an active intent: admitted (the duration the
                                          layer grants) or rejected, with its reasons.
  GET  /overlays/{id}                     active, or expired once past the granted duration (the stub's clock)
  POST /overlays/{id}/cancellation        end it (idempotent)
  GET  /health
  POST /_stub/control                     {"mode": "timeout" | "invalid" | null}: the failure modes the tests need;
                                          {"floor_s": n | null}: the shortest session the profiles allow, lowered so a live
                                          check sees a duration pass in seconds (never set in a demo)

The checks are IBN's (`oss_tools/ibn/feasibility.py`, read 1 Nov 2026), in its words: an access node (EVPN for strict
segmentation), an uplink with the estimated capacity, a CPE with DSCP marking for a POS target of 50 ms or less. The
inventory is its own and synthetic: none of IBN's data is copied. Its identifiers (`AN-…`, `UP-…`, `CPE-…`)
appear in the reasons, which is why the gateway keeps them on its receipt and never lets them leave.

  Munich Marienplatz    feasible: an EVPN, DSCP-marking access node, 1 and 10 Gbps uplinks, a DSCP-marking CPE
  Munich Schwabing      feasible
  Hamburg Altona        not feasible for a POS target of 50 ms or less: its only CPE has no DSCP marking

Terminals (the tills a buyer registers at a site, by its own reference) are known by the layer per site, on a CPE port;
a site's uplink holds PRIORITY_SLOTS prioritised terminals at a time. Both are the layer's own admission, beside the
gateway's commercial budget above it.

Intents live in memory: a restart forgets them (the gateway's own orders are cleared with the session). A real
fulfilment layer answers for its own state; nothing here is a system of record.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

import yaml
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from services.answer import contract
from sim.kafka import REPO_ROOT

PORT = 8640
TIMEOUT_DELAY_S = 3.5
MODES = (None, "timeout", "invalid")
SPEC_PATH = REPO_ROOT / "contracts" / "fulfilment" / "v0" / "fulfilment.yaml"
TEMPLATE = "strict-retail-v3"
PRIORITY_SLOTS = 2  # prioritised terminals one site's uplink holds at a time


def iso(ts: datetime) -> str:
    return ts.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _site(an_id: str, evpn: bool, uplinks: list[tuple[str, int]], cpes: list[tuple[str, bool]]) -> dict:
    caps = ["VLAN", "VXLAN", "DSCP-marking", "policer", "shaper"] + (["EVPN"] if evpn else [])
    return {"access_nodes": [{"id": an_id, "capabilities": caps}],
            "uplinks": [{"id": i, "capacity_mbps": mbps, "state": "available"} for i, mbps in uplinks],
            "cpes": [{"id": i, "feature_set": ["VLAN", "QoS-8class"] + (["DSCP-marking"] if dscp else ["no-DSCP-marking"])}
                     for i, dscp in cpes]}


INVENTORY = {
    "Munich Marienplatz": _site("AN-MUC-MAR-01", True, [("UP-MUC-MAR-F1", 1000), ("UP-MUC-MAR-F10", 10000)],
                                [("CPE-MUC-MAR-C1", True), ("CPE-MUC-MAR-C2", True)]),
    "Munich Schwabing": _site("AN-MUC-SCH-02", True, [("UP-MUC-SCH-F1", 1000)], [("CPE-MUC-SCH-C1", True)]),
    "Munich Pasing": _site("AN-MUC-PAS-03", True, [("UP-MUC-PAS-F1", 1000)], [("CPE-MUC-PAS-C1", True)]),
    "Hamburg Altona": _site("AN-HAM-ALT-01", True, [("UP-HAM-ALT-F1", 1000)], [("CPE-HAM-ALT-M1", False)]),
}
# terminal reference (the buyer's) -> the CPE port it sits on, per site
TERMINALS = {
    "Munich Marienplatz": {"till-marienplatz-1": "CPE-MUC-MAR-C1 port 1", "till-marienplatz-2": "CPE-MUC-MAR-C1 port 2",
                           "till-marienplatz-3": "CPE-MUC-MAR-C2 port 1"},
    "Munich Schwabing": {"till-schwabing-1": "CPE-MUC-SCH-C1 port 1"},
    "Munich Pasing": {"till-pasing-1": "CPE-MUC-PAS-C1 port 1", "till-pasing-2": "CPE-MUC-PAS-C1 port 2"},
    "Hamburg Altona": {"till-altona-1": "CPE-HAM-ALT-M1 port 1"},
}
# what the layer publishes (the CAMARA QoS Profiles' names); QOS_E is not offered yet
PROFILES = {
    "QOS_S": {"description": "Small: a steady path for light, latency-tolerant flows", "status": "ACTIVE", "priority": 40,
              "packetDelayBudgetMs": 40, "minDurationSeconds": 300, "maxDurationSeconds": 28800},
    "QOS_M": {"description": "Medium: low latency for interactive flows", "status": "ACTIVE", "priority": 30,
              "packetDelayBudgetMs": 20, "minDurationSeconds": 300, "maxDurationSeconds": 21600},
    "QOS_L": {"description": "Large: the tightest latency, for payment and point-of-sale flows", "status": "ACTIVE", "priority": 20,
              "packetDelayBudgetMs": 10, "minDurationSeconds": 300, "maxDurationSeconds": 14400},
    "QOS_E": {"description": "Enhanced: not offered yet", "status": "INACTIVE", "priority": 10,
              "packetDelayBudgetMs": 5, "minDurationSeconds": 300, "maxDurationSeconds": 3600},
}


def resolve(name: str) -> str | None:
    """The site by name: exact, ignoring case, else every word of the hint inside one name (IBN's regex fallback)."""
    hint = (name or "").strip().lower()
    for site in INVENTORY:
        if site.lower() == hint:
            return site
    tokens = [t for t in hint.split() if len(t) >= 3]
    hits = [s for s in INVENTORY if tokens and all(t in s.lower() for t in tokens)]
    return hits[0] if len(hits) == 1 else None


def estimated_mbps(services: list[str], kiosks: int | None) -> int:
    """IBN's coarse estimate from the service mix, plus 150 Mbps headroom, at least 200."""
    total = sum({"pos": 50, "guest_wifi": 200, "camera_uplink": 100, "voip": 50}.get(s, 0) for s in services)
    if "kiosk" in services:
        total += 30 * (kiosks or 1)
    return max(total + 150, 200)


def evaluate(site: str | None, services: list[str], targets: dict) -> tuple[list[dict], int]:
    """IBN's feasibility, as reasons ([] when feasible) and the estimated demand. The words are IBN's."""
    if site is None:
        return [{"code": "SITE_UNRESOLVED", "target": "site",
                 "detail": "Intent has no resolved site — cannot match to inventory."}], 0
    inv, why = INVENTORY[site], []
    node = inv["access_nodes"][0] if inv["access_nodes"] else None
    if not node:
        why.append({"code": "NO_ACCESS_NODE", "target": "site", "detail": "No access node provisioned at this site."})
    elif targets.get("segmentation") == "strict" and "EVPN" not in node["capabilities"]:
        why.append({"code": "NO_EVPN", "target": "segmentation",
                    "detail": f"Access node {node['id']} does not support EVPN — required for strict segmentation."})
    need = estimated_mbps(services, targets.get("kioskCount"))
    eligible = [u for u in inv["uplinks"] if u["capacity_mbps"] >= need and u["state"] in ("available", "active")]
    if inv["uplinks"] and not eligible:
        largest = max(u["capacity_mbps"] for u in inv["uplinks"])
        why.append({"code": "UPLINK_CAPACITY", "target": "capacity",
                    "detail": f"No uplink meets estimated demand ({need} Mbps); largest available is {largest} Mbps."})
    elif not inv["uplinks"]:
        why.append({"code": "NO_UPLINK", "target": "capacity", "detail": "No uplink resources catalogued at this site."})
    latency = targets.get("posLatencyMs")
    if latency and latency <= 50 and inv["cpes"] and not [c for c in inv["cpes"] if "DSCP-marking" in c["feature_set"]]:
        why.append({"code": "NO_DSCP_CPE", "target": "pos_latency_ms",
                    "detail": "No CPE with DSCP-marking available — required for tight POS latency targets."})
    return why, need


class Stub:
    def __init__(self, clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc), sleep=time.sleep):
        self.clock, self.sleep = clock, sleep
        self.lock = threading.Lock()
        self.mode: str | None = None
        self.floor_s: int | None = None
        self.intents: dict[str, dict] = {}
        self.overlays: dict[str, dict] = {}
        self.calls: list[tuple[str, str]] = []
        self.next = 1
        self.next_overlay = 1

    def control(self, body: dict) -> dict:
        with self.lock:
            if "mode" in body:
                if body["mode"] not in MODES:
                    raise ValueError(f"mode must be one of {MODES}")
                self.mode = body["mode"]
            if "floor_s" in body:
                if body["floor_s"] is not None and not (isinstance(body["floor_s"], int) and body["floor_s"] >= 1):
                    raise ValueError("floor_s must be a positive integer or null")
                self.floor_s = body["floor_s"]
            return self.state()

    def state(self) -> dict:
        by_state: dict[str, int] = {}
        for i in self.intents.values():
            by_state[i["state"]] = by_state.get(i["state"], 0) + 1
        overlays = sum(1 for o in self.overlays.values() if self.overlay_state(o) == "active")
        return {"mode": self.mode, "floor_s": self.floor_s, "intents": len(self.intents), "by_state": by_state, "overlays": overlays,
                "calls": len(self.calls)}

    @staticmethod
    def problem(status: int, code: str, message: str) -> tuple[int, dict]:
        return status, {"status": status, "code": code, "message": message}

    def view(self, intent: dict) -> dict:
        keys = ("intentId", "state", "siteName", "services", "targets", "planRef", "submittedAt", "activatedAt")
        out = {k: intent[k] for k in keys if intent.get(k) is not None}
        if self.mode == "invalid":
            out["state"] = "perhaps"  # not a state the interface allows
        return out

    def find(self, intent_id: str) -> dict | None:
        return self.intents.get(intent_id)

    def submit(self, body: dict) -> tuple[int, dict]:
        with self.lock:
            self.calls.append(("submit", body.get("siteName", "")))
            intent_id = f"SIM-{self.next:03d}"
            self.next += 1
            intent = {"intentId": intent_id, "state": "submitted", "siteName": body["siteName"], "services": body.get("services", []),
                      "targets": body.get("targets", {}), "submittedAt": iso(self.clock()), "history": []}
            self.intents[intent_id] = intent
            return 201, self.view(intent)

    def get(self, intent_id: str) -> tuple[int, dict]:
        intent = self.find(intent_id)
        return (200, self.view(intent)) if intent else self.problem(404, "NOT_FOUND", f"Intent {intent_id} not found.")

    def feasibility(self, intent_id: str) -> tuple[int, dict]:
        with self.lock:
            self.calls.append(("feasibility", intent_id))
            intent = self.find(intent_id)
            if not intent:
                return self.problem(404, "NOT_FOUND", f"Intent {intent_id} not found.")
            if intent["state"] in ("cancelled", "closed", "active"):
                return self.problem(409, "CONFLICT", f"Intent {intent_id} is {intent['state']}.")
            reasons, need = evaluate(resolve(intent["siteName"]), intent["services"], intent["targets"])
            if reasons:
                intent["history"].append("feasibility_failed")
            else:
                intent["state"] = "feasible"
                intent["history"].append("feasibility_passed")
            out = {"intentId": intent_id, "feasible": not reasons, "state": intent["state"] if not reasons else "submitted",
                   "reasons": reasons, "estimatedMbps": need, "checkedAt": iso(self.clock())}
            if self.mode == "invalid":
                out["feasible"] = "maybe"
            return 200, out

    def plan(self, intent_id: str) -> tuple[int, dict]:
        with self.lock:
            self.calls.append(("plan", intent_id))
            intent = self.find(intent_id)
            if not intent:
                return self.problem(404, "NOT_FOUND", f"Intent {intent_id} not found.")
            if intent["state"] not in ("feasible", "planned"):
                return self.problem(409, "CONFLICT", f"Cannot plan {intent_id} from state '{intent['state']}'. Check feasibility first.")
            stamp = self.clock().strftime("%Y%m%d%H%M%S")
            intent["state"], intent["planRef"] = "planned", f"PLAN-{intent_id}-{stamp}"
            _, need = evaluate(resolve(intent["siteName"]), intent["services"], intent["targets"])
            return 200, {"intentId": intent_id, "planRef": intent["planRef"], "template": TEMPLATE, "estimatedMbps": need,
                         "state": "planned"}

    def activation(self, intent_id: str) -> tuple[int, dict]:
        with self.lock:
            self.calls.append(("activation", intent_id))
            intent = self.find(intent_id)
            if not intent:
                return self.problem(404, "NOT_FOUND", f"Intent {intent_id} not found.")
            if intent["state"] == "active":
                return 200, self.view(intent)
            if intent["state"] not in ("planned", "feasible"):
                return self.problem(409, "CONFLICT", f"Cannot activate {intent_id} from state '{intent['state']}'.")
            intent["state"], intent["activatedAt"] = "active", iso(self.clock())
            intent["history"].append("activated")
            return 200, self.view(intent)

    def cancellation(self, intent_id: str, reason: str | None) -> tuple[int, dict]:
        with self.lock:
            self.calls.append(("cancellation", intent_id))
            intent = self.find(intent_id)
            if not intent:
                return self.problem(404, "NOT_FOUND", f"Intent {intent_id} not found.")
            if intent["state"] not in ("cancelled", "closed"):
                intent["state"] = "cancelled"
                intent["history"].append(f"cancelled: {reason or 'customer request'}")
                self.end_overlays(intent_id)
            return 200, self.view(intent)

    # ----- profiles and overlays --------------------------------------------------------------------------

    def profile(self, name: str) -> dict | None:
        """The profile as published now: its shortest session lowered to `floor_s` when a check asked."""
        p = PROFILES.get(name)
        return None if p is None else {**p, "minDurationSeconds": min(p["minDurationSeconds"], self.floor_s or p["minDurationSeconds"])}

    def profiles(self) -> tuple[int, dict]:
        with self.lock:
            self.calls.append(("profiles", ""))
            return 200, {"profiles": [{"name": n, **self.profile(n)} for n in PROFILES]}

    def overlay_state(self, overlay: dict) -> str:
        """`active` until the granted duration has passed on this clock, then `expired`; ended is final."""
        if overlay["state"] == "active" and self.clock() >= datetime.fromisoformat(overlay["expiresAt"].replace("Z", "+00:00")):
            return "expired"
        return overlay["state"]

    def overlay_view(self, overlay: dict) -> dict:
        keys = ("overlayId", "intentId", "deviceRef", "profile", "reasons", "grantedDurationSeconds", "startedAt", "expiresAt", "endedAt")
        return {**{k: overlay[k] for k in keys if overlay.get(k) is not None}, "state": self.overlay_state(overlay)}

    def overlay(self, intent_id: str, body: dict) -> tuple[int, dict]:
        with self.lock:
            self.calls.append(("overlay", intent_id))
            intent = self.find(intent_id)
            if not intent:
                return self.problem(404, "NOT_FOUND", f"Intent {intent_id} not found.")
            if intent["state"] != "active":
                return self.problem(409, "CONFLICT", f"Intent {intent_id} is {intent['state']}: only an active one takes an overlay.")
            site = resolve(intent["siteName"])
            terminals = TERMINALS.get(site, {})
            profile = self.profile(body["profile"])
            reasons = []
            if body["deviceRef"] not in terminals:
                reasons.append({"code": "DEVICE_UNKNOWN", "target": "device",
                                "detail": f"Terminal {body['deviceRef']} is not registered on any CPE port at {site}."})
            if profile is None or profile["status"] != "ACTIVE":
                reasons.append({"code": "PROFILE_NOT_OFFERED", "target": "profile",
                                "detail": f"Profile {body['profile']} is not offered at {site}."})
            live = [o for o in self.overlays.values() if o["intentId"] == intent_id and self.overlay_state(o) == "active"]
            if any(o["deviceRef"] == body["deviceRef"] for o in live):
                reasons.append({"code": "DEVICE_ALREADY_PRIORITISED", "target": "device",
                                "detail": f"Terminal {body['deviceRef']} already holds a priority overlay at {site}."})
            elif len(live) >= PRIORITY_SLOTS:
                uplink = INVENTORY[site]["uplinks"][0]["id"]
                reasons.append({"code": "OVERLAY_CAPACITY", "target": "capacity",
                                "detail": f"Uplink {uplink} holds {PRIORITY_SLOTS} prioritised terminals: no room for another."})
            overlay_id = f"OVL-{self.next_overlay:03d}"
            self.next_overlay += 1
            overlay = {"overlayId": overlay_id, "intentId": intent_id, "deviceRef": body["deviceRef"], "profile": body["profile"],
                       "state": "rejected" if reasons else "active", "reasons": reasons}
            if not reasons:
                granted = min(max(body["durationSeconds"], profile["minDurationSeconds"]), profile["maxDurationSeconds"])
                now = self.clock()
                overlay.update(grantedDurationSeconds=granted, startedAt=iso(now), expiresAt=iso(now + timedelta(seconds=granted)))
            self.overlays[overlay_id] = overlay
            return 201, self.overlay_view(overlay)

    def get_overlay(self, overlay_id: str) -> tuple[int, dict]:
        overlay = self.overlays.get(overlay_id)
        return (200, self.overlay_view(overlay)) if overlay else self.problem(404, "NOT_FOUND", f"Overlay {overlay_id} not found.")

    def overlay_cancellation(self, overlay_id: str) -> tuple[int, dict]:
        with self.lock:
            self.calls.append(("overlay_cancellation", overlay_id))
            overlay = self.overlays.get(overlay_id)
            if not overlay:
                return self.problem(404, "NOT_FOUND", f"Overlay {overlay_id} not found.")
            if self.overlay_state(overlay) == "active":
                overlay["state"], overlay["endedAt"] = "ended", iso(self.clock())
            return 200, self.overlay_view(overlay)

    def end_overlays(self, intent_id: str) -> None:
        """A cancelled intent takes its overlays with it."""
        for overlay in self.overlays.values():
            if overlay["intentId"] == intent_id and self.overlay_state(overlay) == "active":
                overlay["state"], overlay["endedAt"] = "ended", iso(self.clock())


def create_app(stub: Stub | None = None) -> FastAPI:
    stub = stub or Stub()
    spec = contract.Spec(yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8")))
    app = FastAPI(title="Fulfilment layer stub", docs_url=None, redoc_url=None, openapi_url=None)

    def reply(result: tuple[int, dict]) -> JSONResponse:
        return JSONResponse(result[1], status_code=result[0])

    def slow() -> None:
        if stub.mode == "timeout":
            stub.sleep(TIMEOUT_DELAY_S)

    async def body_of(request: Request):
        raw = await request.body()
        try:
            return json.loads(raw) if raw else {}
        except ValueError:
            return None

    @app.get("/health")
    def health():
        return {"status": "ok", "stub": True, **stub.state()}

    @app.post("/intents")
    async def submit(request: Request):
        body = await body_of(request)
        if not isinstance(body, dict) or not spec.complies(body, "IntentRequest"):
            return reply(stub.problem(400, "INVALID_ARGUMENT", "The request does not comply with IntentRequest."))
        slow()
        return reply(stub.submit(body))

    @app.get("/intents/{intent_id}")
    def get(intent_id: str):
        slow()
        return reply(stub.get(intent_id))

    @app.post("/intents/{intent_id}/feasibility")
    def feasibility(intent_id: str):
        slow()
        return reply(stub.feasibility(intent_id))

    @app.post("/intents/{intent_id}/plan")
    def plan(intent_id: str):
        slow()
        return reply(stub.plan(intent_id))

    @app.post("/intents/{intent_id}/activation")
    def activation(intent_id: str):
        slow()
        return reply(stub.activation(intent_id))

    @app.post("/intents/{intent_id}/cancellation")
    async def cancellation(intent_id: str, request: Request):
        body = await body_of(request)
        if not isinstance(body, dict) or not spec.complies(body, "CancelRequest"):
            return reply(stub.problem(400, "INVALID_ARGUMENT", "The request does not comply with CancelRequest."))
        slow()
        return reply(stub.cancellation(intent_id, body.get("reason")))

    @app.get("/qos-profiles")
    def qos_profiles():
        slow()
        return reply(stub.profiles())

    @app.post("/intents/{intent_id}/overlays")
    async def overlay(intent_id: str, request: Request):
        body = await body_of(request)
        if not isinstance(body, dict) or not spec.complies(body, "OverlayRequest"):
            return reply(stub.problem(400, "INVALID_ARGUMENT", "The request does not comply with OverlayRequest."))
        slow()
        return reply(stub.overlay(intent_id, body))

    @app.get("/overlays/{overlay_id}")
    def get_overlay(overlay_id: str):
        slow()
        return reply(stub.get_overlay(overlay_id))

    @app.post("/overlays/{overlay_id}/cancellation")
    async def overlay_cancellation(overlay_id: str, request: Request):
        body = await body_of(request)
        if not isinstance(body, dict) or not spec.complies(body, "CancelRequest"):
            return reply(stub.problem(400, "INVALID_ARGUMENT", "The request does not comply with CancelRequest."))
        slow()
        return reply(stub.overlay_cancellation(overlay_id))

    @app.post("/_stub/control")
    async def control(request: Request):
        try:
            return stub.control(await body_of(request) or {})
        except (ValueError, TypeError) as e:
            return JSONResponse({"detail": str(e)}, status_code=400)

    return app
