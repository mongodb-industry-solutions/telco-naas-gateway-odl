"""The Agents view's door to the agent fleet: `sim/fleet.py`, its own process (:8680; the demo's :8690).

The console never calls the gateway as an agent: the fleet does, with each agent's own secret and token. This module
is the console's only path to it, as product_call.py is to the answer service (a test fails if
FLEET_URL is used anywhere else in services/dashboard/):
- `fleet_status()`: GET /fleet, cached briefly. Reading it is also what keeps the fleet calling: it calls on its
  cadence only while the Agents view watches.
- `call_now(principal_id)`: POST /agents/{id}/call, one call by that agent now, returned whole.
- `run(seconds, rate, applications)`: POST /fleet/run, the fleet at load for a while ("Run the fleet for
  60 s"); `applications` limits it to those applications' agents ("Simulate requests", at the fleet's own rate
  for them); the run's progress is in fleet_status()["run"].
The console writes nothing; the answer service writes the receipts.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable

DEFAULT_URL = "http://127.0.0.1:8680"
STATUS_CACHE_S = 1.0

Http = Callable[[str, str], tuple[int, dict]]  # (method, url) -> (status, json)


def fleet_url() -> str:
    return os.environ.get("FLEET_URL", DEFAULT_URL).rstrip("/")


def http(method: str, url: str, timeout_s: float = 30.0) -> tuple[int, dict]:
    req = urllib.request.Request(url, data=b"" if method == "POST" else None, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


_status: dict = {"at": 0.0, "value": None}


def fleet_status(get: Http = http, force: bool = False) -> dict:
    if not force and _status["value"] is not None and time.monotonic() - _status["at"] < STATUS_CACHE_S:
        return _status["value"]
    url = fleet_url()
    try:
        code, body = get("GET", f"{url}/fleet")
        value = {"reachable": code == 200, "url": url, **(body if code == 200 else {})}
    except OSError as e:
        value = {"reachable": False, "url": url, "error": type(e).__name__, "agents": []}
    _status.update(at=time.monotonic(), value=value)
    return value


RUN_SECONDS, RUN_RATE = 60, 25  # one answer service tops out near 25 calls a second; check_fleet's replicas reach 50


SIMULATE_SECONDS = 30  # "Simulate requests": one application's agents for half a minute


def run(seconds: float = RUN_SECONDS, rate: float | None = RUN_RATE, post: Callable | None = None,
        applications: list[str] | None = None) -> dict:
    url = fleet_url()
    send = post or (lambda u, body: _post_json(u, body))
    payload = {"seconds": seconds, **({"rate": rate} if rate is not None else {}), **({"applications": applications} if applications else {})}
    try:
        code, body = send(f"{url}/fleet/run", payload)
    except OSError as e:
        return {"ok": False, "unreachable": True,
                "reason": f"The agent fleet is not reachable at {url} ({type(e).__name__}): start it with make dashboard."}
    _status["at"] = 0.0  # the next status read sees the run
    return body if code == 200 else {"ok": False, "reason": body.get("reason") or f"The fleet answered HTTP {code}."}


def _post_json(url: str, body: dict, timeout_s: float = 10.0) -> tuple[int, dict]:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST", headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


def call_now(principal_id: str, post: Http = http) -> dict:
    url = fleet_url()
    try:
        code, body = post("POST", f"{url}/agents/{principal_id}/call")
    except OSError as e:
        return {"ok": False, "unreachable": True,
                "reason": f"The agent fleet is not reachable at {url} ({type(e).__name__}): start it with make dashboard."}
    return body if code == 200 else {"ok": False, "reason": body.get("reason") or f"The fleet answered HTTP {code}."}
