"""The simulated partner sink: stands in for every partner's callback host, so a push has somewhere to land.

Usage (from the repo root):
  make sink                                              # = uv run python -m sim.partner_sink
  uv run python -m sim.partner_sink --port 8600 --fail 504 --times 2

Every POST to any path is a callback: the sink records it (path, CloudEvent, received-at, the status it answered) and
answers 204, as a CAMARA notification listener does. The seeded callback hosts are `*.example`; the emission service
sends to PARTNER_SINK_URL + the declared URL's path, so one sink plays Northstar, Payments and Lattice at once, and
each callback is told apart by its path.

Failure modes, for the retry path: `--fail 504` answers 504 to every callback; `--times N` fails the next N, then
acknowledges again; `--fail 410` says the callback is gone. `POST /_sink/control {"fail": 504, "times": 2}` changes
the mode while it runs (`{"fail": null}` recovers). A body that is not a CloudEvent gets 400, as a real listener would.

TMF931 listeners: a POST to a path under `/listener/` is a TM Forum notification, the desk telling a channel
partner its order's state (`ApiProductOrderStateChangeEvent`). It is recorded the same way and answered 204 if it is a
TMF Event (`@type`, `eventId`, `eventType`, `event`), 400 otherwise. The failure modes are the CAMARA callbacks' (the
Sandbox's 504 lever), so a listener is always answered: the lever's count is never spent on an order notification.

Read back with `GET /_sink/received?since=<seq>&path=<prefix>`; `GET /health` for the launchers. Records also go to
.demo/partner-sink.jsonl. An Authorization header is recorded as its scheme only, never the token.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import urllib.request
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from ingest import demo_lock

PORT = 8600
CLOUDEVENT_REQUIRED = ("id", "source", "specversion", "type", "time")  # CloudEvent in sim-swap-subscriptions.yaml
TMF_LISTENER = "/listener/"  # TMF931's notification listeners: {callback}/listener/<EventName>
TMF_EVENT_REQUIRED = ("@type", "eventId", "eventType", "event")  # TMF931 Event
FAILURES = (410, 500, 502, 503, 504)

Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def log_path() -> Path:
    return demo_lock.demo_dir() / "partner-sink.jsonl"


def scheme_only(value: str | None) -> str | None:
    return value.split(" ", 1)[0] if value else None


class Sink:
    def __init__(self, fail: int | None = None, times: int | None = None, clock: Clock = utc_now, log: Path | None = None):
        self._lock = threading.Lock()
        self._clock, self._log = clock, log
        self.received: list[dict] = []
        self.set_mode(fail, times)

    def set_mode(self, fail: int | None, times: int | None = None) -> dict:
        if fail is not None and fail not in FAILURES:
            raise ValueError(f"fail must be one of {FAILURES} or null")
        if times is not None and times < 1:
            raise ValueError("times must be at least 1")
        with self._lock:
            self.fail, self.times = fail, (times if fail is not None else None)
            return self.mode()

    def mode(self) -> dict:
        return {"fail": self.fail, "times": self.times}

    def _status(self, path: str, body) -> int:
        if TMF_LISTENER in path:
            return 204 if isinstance(body, dict) and all(k in body for k in TMF_EVENT_REQUIRED) else 400
        if not isinstance(body, dict) or any(k not in body for k in CLOUDEVENT_REQUIRED):
            return 400
        if self.fail is None:
            return 204
        if self.times is not None:
            self.times -= 1
            if self.times == 0:  # the last failure: recover after this one
                status, self.fail, self.times = self.fail, None, None
                return status
        return self.fail

    def handle(self, path: str, headers: dict, body) -> int:
        with self._lock:
            status = self._status(path, body)
            record = {"seq": len(self.received) + 1, "at": self._clock().isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                      "path": path, "status": status, "content_type": headers.get("content-type"),
                      "authorization": scheme_only(headers.get("authorization")), "event": body}
            self.received.append(record)
        if self._log is not None:
            self._log.parent.mkdir(parents=True, exist_ok=True)
            with self._log.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record) + "\n")
        return status

    def since(self, seq: int = 0, path: str | None = None) -> list[dict]:
        with self._lock:
            return [r for r in self.received if r["seq"] > seq and (path is None or r["path"].startswith(path))]


def create_app(sink: Sink) -> FastAPI:
    app = FastAPI(title="Partner sink (simulated)", docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/health")
    def health():
        return {"status": "ok", "mode": sink.mode(), "received": len(sink.received)}

    @app.get("/_sink/received")
    def received(since: int = 0, path: str | None = None):
        return {"received": sink.since(since, path), "mode": sink.mode()}

    @app.post("/_sink/control")
    async def control(request: Request):
        body = await request.json()
        try:
            return {"mode": sink.set_mode(body.get("fail"), body.get("times"))}
        except ValueError as e:
            return JSONResponse({"status": 400, "code": "INVALID_ARGUMENT", "message": str(e)}, status_code=400)

    @app.post("/{path:path}")
    async def callback(path: str, request: Request):
        try:
            body = await request.json()
        except ValueError:
            body = None
        status = sink.handle("/" + path, {k.lower(): v for k, v in request.headers.items()}, body)
        if status == 204:
            return Response(status_code=204)
        code = {400: "INVALID_ARGUMENT", 410: "GONE"}.get(status, "UNAVAILABLE")
        return JSONResponse({"status": status, "code": code, "message": "simulated partner sink"}, status_code=status)

    return app


def control(base: str, fail: int | None, times: int | None = None, timeout_s: float = 5.0) -> dict:
    """Set a running sink's mode (the console's partner-callback lever, the harness): {"mode": {...}}."""
    req = urllib.request.Request(base.rstrip("/") + "/_sink/control", data=json.dumps({"fail": fail, "times": times}).encode(),
                                 method="POST", headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout_s) as r:
        return json.loads(r.read())


def status(base: str, timeout_s: float = 2.0) -> dict:
    """A running sink's /health: {"status", "mode", "received"}."""
    with urllib.request.urlopen(base.rstrip("/") + "/health", timeout=timeout_s) as r:
        return json.loads(r.read())


def main(argv: list[str] | None = None) -> int:
    import uvicorn

    parser = argparse.ArgumentParser(prog="sim.partner_sink", description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--fail", type=int, choices=FAILURES, help="answer every callback with this status")
    parser.add_argument("--times", type=int, help="with --fail: fail only the next N callbacks, then acknowledge")
    args = parser.parse_args(argv)
    if args.times is not None and args.fail is None:
        parser.error("--times needs --fail")
    sink = Sink(args.fail, args.times, log=log_path())
    print(f"partner sink on http://127.0.0.1:{args.port} · mode {sink.mode()} · log {log_path()}", flush=True)
    uvicorn.run(create_app(sink), host="127.0.0.1", port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
