"""Simulated consent platform: legal-basis changes posted to the receiver as webhooks.

Usage (from the repo root; the receiver must be running: make receiver):
  uv run python -m sim.consent grant|withdraw|expire --subscriber N [--purpose dpv:…] [--basis …] [--external-id]
  uv run python -m sim.consent retry --subscriber N                 # one withdrawal, delivered twice
  uv run python -m sim.consent late --subscriber N [--hold-s 5]     # withdraw, then grant; the grant arrives first
  uv run python -m sim.consent unknown                              # a number outside the estate
  uv run python -m sim.consent status [--subscriber N]              # the platform's versions (read-only)
  uv run python -m sim.consent reset --yes                          # forget the platform's versions

Consent platforms' webhooks are vendor-specific; the body is our documented shape with W3C DPV purposes
(schemas/consent-change-notification.schema.json). The platform is the system of record for the version:
every change advances it (lb-1 is what the estate's initial sync loaded, sim/estate.py), and the platform keeps its
versions in .demo/consent-platform.json. Every eventTime is a clock reading taken when the change happens.

Exit codes: 0 ok · 1 failed (a non-204 answer) · 2 usage.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from ingest import demo_lock
from sim.callback import RECEIVER, Post, http_post, report_line
from sim.envelope import utc_iso
from sim.estate import LEGAL_BASIS, PURPOSE
from sim.identity import UNKNOWN_MSISDN, external_id, msisdn, subscriber_id

PATH = "/consent/notifications"
BASES = ("consent", "contract", "legitimate_interest")
STATUS = {"grant": "granted", "withdraw": "withdrawn", "expire": "expired"}

Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def state_path() -> Path:
    return demo_lock.demo_dir() / "consent-platform.json"


class Platform:
    """The platform's record per (subscriber, purpose): version number, basis, status. Starts where the estate's
    initial sync left every subscriber: lb-1, legitimate interest, granted, for the fraud purpose."""

    def __init__(self, path: Path):
        self.path = path
        self.records = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    def current(self, sid: str, purpose: str) -> dict:
        start = {"version": int(LEGAL_BASIS["version"].removeprefix("lb-")), "basis": LEGAL_BASIS["basis"],
                 "status": LEGAL_BASIS["status"]} if purpose == PURPOSE else {"version": 0, "basis": None, "status": None}
        return self.records.get(f"{sid}|{purpose}", start)

    def change(self, sid: str, purpose: str, status: str, basis: str | None) -> dict:
        now = self.current(sid, purpose)
        new = {"version": now["version"] + 1, "basis": basis or now["basis"] or "consent", "status": status}
        self.records[f"{sid}|{purpose}"] = new
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.records, indent=2, sort_keys=True), encoding="utf-8")
        return new


def body(sid: str, who: dict, purpose: str, rec: dict, at: datetime) -> dict:
    return {"eventId": f"cmp-{uuid.uuid4()}", "eventTime": utc_iso(at), "subject": who, "purpose": purpose,
            "basis": rec["basis"], "status": rec["status"], "version": f"lb-{rec['version']}"}


def _who(n: int, by_external: bool) -> dict:
    return {"externalId": external_id(n)} if by_external else {"msisdn": msisdn(n)}


def _send(post: Post, b: dict, what: str) -> dict:
    status, ids, detail = post(PATH, b)
    return {"what": what, "status": status, "event_ids": ids, "detail": detail, "body": b}


def change(post: Post, platform: Platform, n: int, verb: str, purpose: str = PURPOSE, basis: str | None = None,
           by_external: bool = False, clock: Clock = utc_now) -> list[dict]:
    sid = subscriber_id(n)
    at = clock()
    rec = platform.change(sid, purpose, STATUS[verb], basis)
    b = body(sid, _who(n, by_external), purpose, rec, at)
    return [_send(post, b, f"{verb} subscriber={sid} purpose={purpose} version={b['version']}")]


def retry(post: Post, platform: Platform, n: int, clock: Clock = utc_now) -> list[dict]:
    sid = subscriber_id(n)
    at = clock()
    b = body(sid, _who(n, False), PURPOSE, platform.change(sid, PURPOSE, "withdrawn", None), at)
    return [_send(post, b, f"withdraw subscriber={sid} version={b['version']}"),
            _send(post, b, f"retry subscriber={sid} version={b['version']}")]


def late(post: Post, platform: Platform, n: int, hold_s: float = 5.0, clock: Clock = utc_now,
         sleep: Callable[[float], None] = time.sleep) -> list[dict]:
    """A (withdraw) happens, then B (grant); B is delivered first and A after it. B is the newer truth."""
    sid = subscriber_id(n)
    a = body(sid, _who(n, False), PURPOSE, platform.change(sid, PURPOSE, "withdrawn", None), clock())
    sleep(hold_s)
    b = body(sid, _who(n, False), PURPOSE, platform.change(sid, PURPOSE, "granted", None), clock())
    return [_send(post, b, f"B grant (newer) subscriber={sid} version={b['version']}"),
            _send(post, a, f"A withdraw (older, late) subscriber={sid} version={a['version']}")]


def unknown(post: Post, clock: Clock = utc_now) -> list[dict]:
    b = body("sub-999999", {"msisdn": UNKNOWN_MSISDN}, PURPOSE,
             {"version": 2, "basis": "legitimate_interest", "status": "withdrawn"}, clock())
    return [_send(post, b, "withdraw for a number outside the estate")]


def _print(results: list[dict]) -> int:
    for r in results:
        print(report_line("posted", r["what"], r["status"], r["event_ids"], r["detail"]))
    return 0 if all(r["status"] == 204 for r in results) else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sim.consent", description=__doc__.splitlines()[0])
    parser.add_argument("--receiver", default=RECEIVER)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for verb in STATUS:
        p = sub.add_parser(verb)
        p.add_argument("--subscriber", type=int, required=True)
        p.add_argument("--purpose", default=PURPOSE)
        p.add_argument("--basis", choices=BASES)
        p.add_argument("--external-id", action="store_true")
    sub.add_parser("retry").add_argument("--subscriber", type=int, required=True)
    p = sub.add_parser("late")
    p.add_argument("--subscriber", type=int, required=True)
    p.add_argument("--hold-s", type=float, default=5.0)
    sub.add_parser("unknown")
    sub.add_parser("status").add_argument("--subscriber", type=int)
    sub.add_parser("reset").add_argument("--yes", action="store_true")
    args = parser.parse_args(argv)

    platform = Platform(state_path())
    if args.cmd == "status":
        sid = subscriber_id(args.subscriber) if args.subscriber else None
        rows = {k: v for k, v in platform.records.items() if sid is None or k.startswith(sid + "|")}
        print(json.dumps(rows or "every subscriber at the initial sync (lb-1, legitimate_interest, granted)", indent=2))
        return 0
    if args.cmd == "reset":
        if not args.yes:
            print("reset forgets every version the platform has issued; pass --yes", file=sys.stderr)
            return 2
        state_path().unlink(missing_ok=True)
        print("consent platform reset: every subscriber back at the initial sync's lb-1")
        return 0

    post = http_post(args.receiver)
    try:
        if args.cmd in STATUS:
            return _print(change(post, platform, args.subscriber, args.cmd, args.purpose, args.basis, args.external_id))
        if args.cmd == "retry":
            return _print(retry(post, platform, args.subscriber))
        if args.cmd == "late":
            return _print(late(post, platform, args.subscriber, args.hold_s))
        return _print(unknown(post))
    except OSError as e:
        print(f"failed: receiver not reachable at {args.receiver} ({type(e).__name__}); start it with make receiver",
              file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
