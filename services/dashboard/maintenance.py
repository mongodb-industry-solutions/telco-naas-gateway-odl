"""The hosted demo's maintenance, from the console's side.

Only when AGW_HOSTED=1 (a hosted pod); the laptop demo's console does none of this.

* **The activity stamp.** An ASGI middleware writes the time of the last *user* action to a local file (never the
  database: the console sends no write command) for every non-GET `/api/*` and for the
  page-load GETs in ACTIVITY_ROUTES. Never the pages' own polling, the `/events` stream, the fleet or the sweeper:
  a test reads every `setInterval` in frontend/ and fails if a polled route is in the list.
  The pod's maintainer (scripts/pod.py) pushes the file to the shared `activity` document.
* **`GET /api/maintenance`**: the lease, the last activity's age and where, the archive generations left.
* **`POST /api/maintenance/clear`**: a JSON body only (a cross-site form can't send one without a preflight, which
  nothing allows; the SSO is in front). It writes `.demo/clear-request.json`; the pod's next tick takes the lease.
"""

from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime, timezone

from ingest import maintenance

# Page-load GETs that count as a user being there. /api/portfolio and /api/agents are left out although their pages are
# user-facing: those pages poll the same route every few seconds, so one open tab would keep the demo "in use" forever
# (K2 correction to the plan's § 5 list). A write through /api/* always counts.
ACTIVITY_ROUTES = (
    r"^/api/landing/text$",
    r"^/api/customers$",
    r"^/api/app/[^/]+$",
    r"^/api/studio(/.*)?$",
    r"^/api/settlement(/.*)?$",
    r"^/api/subscriber/[^/]+$",
    r"^/api/doc$",
)
_ROUTES = [re.compile(r) for r in ACTIVITY_ROUTES]
STAMP_EVERY_S = 1.0  # one write a second at most


def is_activity(method: str, path: str) -> bool:
    if not path.startswith("/api/"):
        return False
    if path.startswith("/api/maintenance"):
        return False  # the control itself is not a presenter being there
    if method not in ("GET", "HEAD", "OPTIONS"):
        return True
    return method == "GET" and any(r.match(path) for r in _ROUTES)


class Stamper:
    def __init__(self, clock=lambda: datetime.now(timezone.utc), mono=time.monotonic, path=None):
        self._clock, self._mono, self._path = clock, mono, path
        self._last = None
        self._lock = threading.Lock()

    def stamp(self) -> None:
        with self._lock:
            if self._last is not None and self._mono() - self._last < STAMP_EVERY_S:
                return
            self._last = self._mono()
        path = self._path or maintenance.activity_file()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"at": self._clock().isoformat(timespec="milliseconds")}), encoding="utf-8")
            tmp.replace(path)
        except OSError:
            pass  # a stamp is a convenience: never a failed request


class ActivityStamp:
    """Pure ASGI (a streaming /events response passes through untouched)."""

    def __init__(self, app, stamp):
        self.app, self.stamp = app, stamp

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and is_activity(scope["method"], scope["path"]):
            self.stamp()
        await self.app(scope, receive, send)


def status(db, at: datetime | None = None) -> dict:
    at = at or datetime.now(timezone.utc)
    lease, activity = maintenance.read(db)
    gens = maintenance.generations(db)
    seen = maintenance.aware(activity["at"]) if activity else None
    last = lease.get("last") or {}
    return {
        "hosted": True,
        "lease": {"state": "clearing" if maintenance.clearing(lease, at) else "idle", "kind": lease.get("kind"),
                  "started_at": maintenance.iso(maintenance.aware(lease.get("started_at"))),
                  "last": {"at": maintenance.iso(maintenance.aware(last.get("at"))), "result": last.get("result"),
                           "kind": last.get("kind")} if last else None},
        "activity": {"at": maintenance.iso(seen), "host": activity.get("host"), "age_s": round((at - seen).total_seconds())}
        if activity else None,
        "generations": len(gens), "generations_max": maintenance.archive_limit(),
        "can_clear": len(gens) < maintenance.archive_limit() and not maintenance.clearing(lease, at),
        "requested": maintenance.request_file().exists(),
        "environment": maintenance.environment_name(),
    }


def request_clear(db, at: datetime | None = None) -> tuple[int, dict]:
    """(status, body). Writes the request file the pod's tick takes; no database write."""
    at = at or datetime.now(timezone.utc)
    s = status(db, at)
    if s["lease"]["state"] == "clearing":
        return 409, {"ok": False, "reason": "A clear is already running."}
    if s["generations"] >= s["generations_max"]:
        return 409, {"ok": False, "reason": f"The archive limit ({s['generations_max']} generations) is reached; "
                                            "the archive is pruned from the laptop before another clear."}
    path = maintenance.request_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"at": at.isoformat(timespec="seconds"), "from": maintenance.environment_name()}), encoding="utf-8")
    return 202, {"ok": True, "requested": True}
