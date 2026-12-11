"""Readiness at the answer: how complete each source the product reads is, right now (receipts v0.4 `readiness`).

The completeness watermark is per source dependency, from its own processor (never a median): the same rule the
console shows (services/dashboard/data/portfolio.watermark), read here with the same read-only call
(ops.workspace_processors, MONGODB_URI_READONLY). A background thread refreshes the processors' state every
REFRESH_S, so no request waits on the stream processing workspace and a paused feed shows on the next call.

Readiness does two separate jobs:
- **facts**, the answer's currency, which is the partner's choice. A dependency feeding the answer's families. FRESH when
  every one is current; otherwise STALE_USABLE within the product's objective (or with none, best_effort), and
  OBJECTIVE_BREACHED beyond it. Then the behaviour decides: answer_marked answers and says so, refuse_if_stale refuses
  with the product's declared 503.
- **authorization**, the legal basis's currency, which is the subscriber's protection, for every product, no opt-out.
  A dependency whose families include legal_basis (the consent feed), against its own objective (a governance
  parameter: the operator's DPO's setting). Beyond it, with the record saying "granted", pull refuses with the generic
  503 UNAVAILABLE (push holds). A record saying "withdrawn" refuses regardless.

A readiness breach is never an authorization denial (receipts.schema.json: no freshness reason exists).
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import datetime

from services.dashboard.data.portfolio import watermark

REFRESH_S = 1.5
STALE_SNAPSHOT_S = 10.0  # a snapshot older than this is not trusted: every dependency's state is unknown
AUTHORIZATION_FAMILIES = {"legal_basis"}


class Workspace:
    """The latest processors snapshot, refreshed in the background. `fetch` returns ops.workspace_processors' shape."""

    def __init__(self, fetch: Callable[[], dict], refresh_s: float = REFRESH_S):
        self.fetch, self.refresh_s = fetch, refresh_s
        self.value: dict = {"error": "not read yet", "processors": {}}
        self.at = 0.0
        self._stop = threading.Event()

    def refresh(self) -> None:
        try:
            value = self.fetch()
        except Exception as e:  # noqa: BLE001 — shown as unknown, never raised into an answer
            value = {"error": f"{type(e).__name__}: {str(e)[:120]}", "processors": {}}
        self.value, self.at = value, time.monotonic()

    def start(self) -> None:
        def loop():
            while not self._stop.is_set():
                self.refresh()
                self._stop.wait(self.refresh_s)
        threading.Thread(target=loop, name="answer-readiness", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def snapshot(self) -> dict:
        if time.monotonic() - self.at > STALE_SNAPSHOT_S:
            return {"error": "processor state older than %.0f s" % STALE_SNAPSHOT_S, "processors": {}}
        return self.value


def behaviour(product: dict, grant: dict | None) -> tuple[str, str]:
    """(behaviour in force, who set it): the grant's override, permitted only when the product isn't best_effort, or
    the product's default. One rule, read by the answer service and shown by the console's policy region."""
    default = (product.get("freshness") or {}).get("behaviour", "best_effort")
    choice = (grant or {}).get("freshness_behaviour")
    if default != "best_effort" and choice in ("answer_marked", "refuse_if_stale"):
        return choice, "grant"
    return default, "product"


def role(dependency: dict) -> str:
    return "authorization" if AUTHORIZATION_FAMILIES & set(dependency.get("families", [])) else "facts"


def marks(dependencies: list[dict], workspace: dict, now: datetime) -> dict:
    """Per dependency, for the receipt: role, watermark state, age and objective."""
    out = {}
    for dep in dependencies:
        wm = watermark(dep, workspace, now)
        entry = {"role": role(dep), "state": wm["state"]}
        if wm["age_ms"] is not None:
            entry["age_ms"] = int(wm["age_ms"])
        if dep.get("objective_watermark_age_ms") is not None:
            entry["objective_ms"] = int(dep["objective_watermark_age_ms"])
        out[dep["dependency_id"]] = entry
    return out


def _beyond(entries: list[dict], objective: int | None) -> tuple[bool, int | None]:
    """(beyond the objective?, the oldest age). An unknown age is beyond any objective: it can't be vouched for."""
    ages = [e.get("age_ms") for e in entries]
    known = [a for a in ages if a is not None]
    oldest = max(known) if known and len(known) == len(ages) else None
    if objective is None:
        return False, oldest
    return oldest is None or oldest > objective, oldest


def authorization(by_dep: dict) -> dict | None:
    """The first authorization dependency beyond its own objective, or None when the legal basis can be vouched for."""
    for dep_id, e in by_dep.items():
        if e["role"] == "authorization" and e["state"] != "current":
            beyond, age = _beyond([e], e.get("objective_ms"))
            if beyond:
                return {"dependency": dep_id, **({"age_ms": age} if age is not None else {}),
                        **({"objective_ms": e["objective_ms"]} if "objective_ms" in e else {})}
    return None


def facts(product: dict, by_dep: dict) -> dict:
    """The answer's currency: {state, beyond, watermark_age_ms?, objective_ms?}."""
    objective = (product.get("freshness") or {}).get("objective_watermark_age_ms")
    entries = [e for e in by_dep.values() if e["role"] == "facts"]
    out: dict = {"objective_ms": int(objective)} if objective is not None else {}
    if all(e["state"] == "current" for e in entries):
        return {"state": "FRESH", "beyond": False, "watermark_age_ms": 0, **out}
    beyond, oldest = _beyond(entries, objective)
    if oldest is not None:
        out["watermark_age_ms"] = int(oldest)
    return {"state": "OBJECTIVE_BREACHED" if beyond else "STALE_USABLE", "beyond": beyond, **out}
