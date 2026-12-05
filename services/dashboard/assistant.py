"""The "Ask the ledger" widget's door to the ledger assistant: `services/assistant`, its own process
(:8950; the demo's :8960). This module is the console's only path to it, as product_call.py is to the answer service
(a test fails if ASSISTANT_URL is used anywhere else in services/dashboard/).

- `status()`: GET /health, cached briefly: whether it's reachable and configured, the identity it reads as.
- `ask(db, question, page)`: POST /ask, then **every cited receipt is checked to exist** in the ledger before the widget
  shows it: found ones come back with what a link needs (application, environment, decision); any that doesn't exist
  is returned apart, as not found, and never shown as a link.
The console writes nothing; the assistant writes nothing (its credential can't).
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

DEFAULT_URL = "http://127.0.0.1:8950"
STATUS_CACHE_S = 2.0
TIMEOUT_S = 150.0
_status: dict = {"at": 0.0, "value": None}


def assistant_url() -> str:
    return os.environ.get("ASSISTANT_URL", DEFAULT_URL).rstrip("/")


def http(method: str, path: str, body: dict | None = None, timeout_s: float = TIMEOUT_S) -> tuple[int, dict]:
    req = urllib.request.Request(assistant_url() + path, data=json.dumps(body).encode() if body is not None else None,
                                 method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}
    except OSError as e:
        return 0, {"reason": f"The assistant isn't reachable ({type(e).__name__})."}


def status(get=http, force: bool = False) -> dict:
    now = time.monotonic()
    if force or _status["value"] is None or now - _status["at"] > STATUS_CACHE_S:
        code, body = get("GET", "/health", None, 5.0)
        _status.update(at=now, value={"reachable": code == 200, "ready": bool(body.get("ready")), "missing": body.get("missing", []),
                                      "identity": body.get("identity"), "model": body.get("model"), "url": assistant_url()})
    return _status["value"]


def verify(db, ids: list[str]) -> tuple[list[dict], list[str]]:
    """The cited receipts that exist, with what a link needs, and the ids that don't."""
    found = {r["receipt_id"]: r for r in db["receipts"].find(
        {"receipt_id": {"$in": ids}},
        {"_id": 0, "receipt_id": 1, "application_id": 1, "environment": 1, "authorization.decision": 1, "product_id": 1})}
    ok = [{"receipt_id": i, "application_id": found[i].get("application_id"), "environment": found[i].get("environment"),
           "product_id": found[i].get("product_id"), "decision": (found[i].get("authorization") or {}).get("decision")}
          for i in ids if i in found]
    return ok, [i for i in ids if i not in found]


def ask(db, question: str, page: dict | None, post=http) -> dict:
    code, body = post("POST", "/ask", {"question": question, "page": page})
    if code != 200 or not body.get("ok"):
        return {"ok": False, "reason": body.get("reason") or f"The assistant answered HTTP {code}."}
    cited, missing = verify(db, body.get("citations") or [])
    return {"ok": True, "answer": body["answer"], "cited": cited, "not_found": missing, "identity": body.get("identity"),
            "calls": body.get("calls", []), "model": body.get("model"), "ms": body.get("ms"), "events": body.get("events", [])}
