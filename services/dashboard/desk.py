"""The Studio's writes: the console asks the desk over HTTP, as the selected operator would.

The console never writes to the database: the desk does (services/desk), in its own process, on its own credential.
This module is the console's only path to it, as product_call.py is its only path to the answer service and
scenarios.py its only path to Kafka; a test fails if DESK_URL is used anywhere else in
services/dashboard/. The desk's verbs (compose, edit, remove) are chosen so the console's no-write guard stays
strict about the database's own command words.

If the desk doesn't answer, the Studio says so plainly and nothing is changed.

A channel partner's order goes to the desk's TMF931 door, as the partner would send it: the body is
sim.partner_order's, the partner names itself in X-Channel-Partner, and the answer is a TMF document, which
`partner_order` reads back into the Studio's {ok, reason} shape.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable

DEFAULT_URL = "http://127.0.0.1:8900"  # make desk; the demo launcher runs its own on :8910
ACTOR = "operator (console)"
STATUS_CACHE_S = 3.0
STEPS = ("product", "sources", "contract", "policy", "offer")


def desk_url() -> str:
    return os.environ.get("DESK_URL", DEFAULT_URL).rstrip("/")


Http = Callable[[str, str, dict | None, dict], tuple[int, dict]]  # (method, url, body, headers) -> (status, json)


def http(method: str, url: str, body: dict | None, headers: dict, timeout_s: float = 10.0) -> tuple[int, dict]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


_status: dict = {"at": 0.0, "value": None}


def desk_status(get: Http = http, force: bool = False) -> dict:
    """Up or down, from the desk's own /health (cached briefly): the Studio says when it can't save."""
    if not force and _status["value"] is not None and time.monotonic() - _status["at"] < STATUS_CACHE_S:
        return _status["value"]
    url = desk_url()
    try:
        code, body = get("GET", f"{url}/health", None, {})
        value = {"reachable": code == 200, "url": url, "session": body.get("session")}
    except OSError as e:
        value = {"reachable": False, "url": url, "error": type(e).__name__}
    _status.update(at=time.monotonic(), value=value)
    return value


class Desk:
    def __init__(self, post: Http = http):
        self._post = post

    def _send(self, path: str, body: dict, actor: str = ACTOR) -> dict:
        try:
            status, out = self._post("POST", desk_url() + path, body, {"X-Actor": actor})
        except OSError as e:
            return {"ok": False, "unreachable": True,
                    "reason": f"The desk is not reachable at {desk_url()} ({type(e).__name__}). Nothing was changed: start it with make desk."}
        if not isinstance(out, dict) or "ok" not in out:
            out = {"ok": 200 <= status < 300, **({"reason": f"The desk answered HTTP {status}."} if status >= 300 else {})}
        return {**out, "http_status": status}

    def compose(self, body: dict) -> dict:
        return self._send("/lines", body)

    def edit(self, line: str, step: str, body: dict) -> dict:
        if step not in STEPS:
            return {"ok": False, "reason": f"The {step} step isn't edited here."}
        return self._send(f"/lines/{line}/edit/{step}", body)

    def remove(self, line: str) -> dict:
        return self._send(f"/lines/{line}/remove", {})

    def keep(self, line: str) -> dict:
        return self._send(f"/lines/{line}/keep", {})

    def baseline(self) -> dict:
        return self._send("/baseline", {})

    def validate(self, line: str) -> dict:
        return self._send(f"/lines/{line}/validate", {})

    def promote(self, line: str, to: str) -> dict:
        return self._send(f"/lines/{line}/promote", {"to": to})

    def certify(self, line: str, reference: str, on: str) -> dict:
        return self._send(f"/lines/{line}/certify", {"reference": reference, "date": on})

    def request_access(self, application_id: str, product_id: str) -> dict:
        """The application's own request, simulated from its workspace: the actor names the application."""
        return self._send("/access-requests", {"application_id": application_id, "product_id": product_id},
                          actor=f"{application_id} (request from its workspace)")

    def approve(self, grant_id: str) -> dict:
        return self._send(f"/grants/{grant_id}/approve", {})

    def grant(self, body: dict) -> dict:
        keep = ("application_id", "product_id", "quota", "rating_profile")
        return self._send("/grants", {k: body[k] for k in keep if k in body})

    # The operator's decisions about a principal; the Agents view calls these
    def suspend(self, principal_id: str, reason: str | None = None) -> dict:
        return self._send(f"/principals/{principal_id}/suspend", {"reason": reason} if reason else {})

    def restore(self, principal_id: str, reason: str | None = None) -> dict:
        return self._send(f"/principals/{principal_id}/restore", {"reason": reason} if reason else {})

    def register(self, body: dict) -> dict:
        keep = ("principal_id", "name", "application_id", "purpose", "environments", "allowed_products", "rate_limit")
        return self._send("/principals", {k: body[k] for k in keep if k in body})

    def rotate(self, principal_id: str, mode: str, grace_s: int | None = None) -> dict:
        return self._send(f"/principals/{principal_id}/rotate", {"mode": mode, **({"grace_s": grace_s} if grace_s else {})})

    def remove_principal(self, principal_id: str) -> dict:
        return self._send(f"/principals/{principal_id}/remove", {})

    def set_policy(self, principal_id: str, body: dict) -> dict:
        return self._send(f"/principals/{principal_id}/policy", {k: body[k] for k in ("allowed_products", "rate_limit") if k in body})

    def partner_order(self, partner: dict, application_id: str, product_id: str) -> dict:
        """The partner's own order, simulated from the application's workspace: one TMF931 ApiProductOrder,
        sent to the desk's TMF931 door as the partner. {ok, order_id, state, grant_id | reason}."""
        from sim.partner_order import BASE, order_body

        actor = f"{partner['name']} (TMF931 order, from {application_id}'s workspace)"
        try:
            status, out = self._post("POST", desk_url() + BASE + "/apiProductOrder", order_body(product_id, application_id),
                                     {"X-Channel-Partner": partner["buyer_id"], "X-Actor": actor})
        except OSError as e:
            return {"ok": False, "unreachable": True,
                    "reason": f"The desk is not reachable at {desk_url()} ({type(e).__name__}). Nothing was ordered: start it with make desk."}
        if status != 201 or not isinstance(out, dict):
            return {"ok": False, "http_status": status, "reason": (out or {}).get("message") or f"The desk answered HTTP {status}."}
        [item] = out.get("productOrderItem") or [{}]
        done = item.get("state") == "completed"
        return {"ok": done, "http_status": status, "order_id": out.get("id"), "state": item.get("state"),
                **({"grant_id": (item.get("product") or {}).get("id")} if done else {"reason": item.get("stateReason")})}
