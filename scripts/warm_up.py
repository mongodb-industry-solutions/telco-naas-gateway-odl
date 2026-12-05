"""Open Munich Marienplatz after a launch: Alpenmarkt orders the store through the gateway, as the Sandbox's
"Open the Munich store" does, so a launch starts with one store open and the fulfilment stub and the gateway agree
(the stub keeps its intents in memory).

Usage (from the repo root):  uv run python scripts/warm_up.py [--backend http://127.0.0.1:8000] [--wait 120]
Started by scripts/console.py (make dashboard). It waits for the console's backend, the answer service and the fulfilment stub, then orders Marienplatz **only
if the gateway holds no pending or active order for it**: idempotent, receipted (an action receipt, as any order),
deterministic (once per launch). **An active order is trusted only while the layer still knows its intent**: the stub
keeps its intents in memory, so a restarted stub leaves the cluster's ACTIVE order orphaned and every boost at the store
would be a 503. The warm-up asks the layer (GET /intents/{ref}); on a definite 404 it cancels the orphaned order through
the gateway (the layer's "not found" is the cancel's answer: nothing left to end) and orders again. A layer that doesn't
answer is left alone. Exit codes: 0 open (ordered now, or already) · 1 the order was refused or the services
didn't answer · 2 no database.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

APPLICATION, SITE = "app-alpenmarkt-stores", "alpen-muc-marienplatz"
ENVIRONMENT = "production"  # production is the environment in use
HELD = ["PENDING", "ACTIVE"]


def held_order(db) -> dict | None:
    return db["site_orders"].find_one({"application_id": APPLICATION, "environment": ENVIRONMENT, "site_ref": SITE,
                                       "state": {"$in": HELD}})


def is_open(db) -> bool:
    return held_order(db) is not None


def layer_knows(fulfilment: str, intent_ref: str, timeout: float = 5) -> bool | None:
    """Whether the fulfilment layer holds the intent: True (200), False (a definite 404), None (it didn't say)."""
    try:
        with urllib.request.urlopen(f"{fulfilment.rstrip('/')}/intents/{intent_ref}", timeout=timeout) as r:
            return r.status == 200
    except urllib.error.HTTPError as e:
        return False if e.code == 404 else None
    except (urllib.error.URLError, OSError):
        return None


def cancel(backend: str, post=None) -> tuple[bool, str]:
    """The cancel-site call for Marienplatz, through the console's backend. (ok, what happened)."""
    url = f"{backend.rstrip('/')}/api/action-call?app={APPLICATION}&env={ENVIRONMENT}&step=cancel-site&site={SITE}"
    try:
        if post is None:
            with urllib.request.urlopen(urllib.request.Request(url, method="POST"), timeout=60) as r:
                body = json.loads(r.read())
        else:
            body = post(url)
    except (urllib.error.URLError, OSError, ValueError) as e:
        return False, f"the console's backend didn't answer: {type(e).__name__}"
    if not body.get("ok"):
        return False, str(body.get("reason") or body)
    state = (body.get("response") or {}).get("state")
    return state == "CANCELLED", f"{state}, receipt {body.get('receipt_id')}"


def order(backend: str, post=None) -> tuple[bool, str]:
    """The order-site call for Marienplatz, through the console's backend. (ok, what happened)."""
    url = f"{backend.rstrip('/')}/api/action-call?app={APPLICATION}&env={ENVIRONMENT}&step=order-site&site={SITE}"
    try:
        if post is None:
            with urllib.request.urlopen(urllib.request.Request(url, method="POST"), timeout=60) as r:
                body = json.loads(r.read())
        else:
            body = post(url)
    except (urllib.error.URLError, OSError, ValueError) as e:
        return False, f"the console's backend didn't answer: {type(e).__name__}"
    if not body.get("ok"):
        return False, str(body.get("reason") or body)
    state = (body.get("response") or {}).get("state")
    return state == "ACTIVE", f"{state}, receipt {body.get('receipt_id')}"


def warm(db, backend: str, say=print, post=None, knows=None) -> int:
    """`knows(intent_ref)`: whether the layer holds the intent (True, False when it definitely doesn't, None when it didn't say);
    without it the cluster's order is trusted, as before."""
    held = held_order(db)
    if held is not None:
        ref = (held.get("fulfilment") or {}).get("intent_ref")
        if knows is None or held.get("state") != "ACTIVE" or not ref or knows(ref) is not False:
            say("warm-up: Munich Marienplatz already has an order; nothing to do")
            return 0
        said = f"warm-up: the layer no longer holds Munich Marienplatz's intent {ref} (it was restarted): closing the orphaned order and ordering again"
        say(said)
        ok, what = cancel(backend, post)
        if not ok:
            say(f"warm-up: the orphaned order could not be closed: {what}")
            return 1
    ok, what = order(backend, post)
    say(f"warm-up: Munich Marienplatz ordered as Alpenmarkt: {what}" if ok else f"warm-up: the order failed: {what}")
    return 0 if ok else 1


def wait_for(urls: list[str], seconds: float, sleep=time.sleep, clock=time.monotonic) -> list[str]:
    """The URLs still not answering after `seconds` (none when all are up)."""
    end, pending = clock() + seconds, list(urls)
    while pending:
        for url in list(pending):
            try:
                with urllib.request.urlopen(url, timeout=3) as r:
                    if r.status == 200:
                        pending.remove(url)
            except (urllib.error.URLError, OSError):
                pass
        if pending and clock() >= end:
            break
        if pending:
            sleep(1)
    return pending


def main(argv: list[str] | None = None) -> int:
    from pymongo import MongoClient

    from sim.kafka import load_env

    parser = argparse.ArgumentParser(prog="warm_up", description=__doc__.splitlines()[0])
    parser.add_argument("--backend", default=f"http://127.0.0.1:{os.environ.get('BACKEND_PORT', '8000')}")
    parser.add_argument("--answer", default=f"http://127.0.0.1:{os.environ.get('ANSWER_PORT', '8700')}")
    parser.add_argument("--fulfilment", default=f"http://127.0.0.1:{os.environ.get('FULFILMENT_PORT', '8640')}")
    parser.add_argument("--wait", type=float, default=120)
    args = parser.parse_args(argv)
    load_env()
    if not os.environ.get("MONGODB_URI"):
        print("warm-up: MONGODB_URI is missing in .env (see env.example)", file=sys.stderr)
        return 2
    down = wait_for([f"{args.backend.rstrip('/')}/api/status", f"{args.answer.rstrip('/')}/health",
                     f"{args.fulfilment.rstrip('/')}/health"], args.wait)
    if down:
        print(f"warm-up: not answering after {args.wait:.0f} s: {', '.join(down)}", file=sys.stderr)
        return 1
    db = MongoClient(os.environ["MONGODB_URI"], tz_aware=True, appname="agent-gateway-demo/warm-up")[os.environ.get("MONGODB_DB", "gateway")]
    return warm(db, args.backend, knows=lambda ref: layer_knows(args.fulfilment, ref))


if __name__ == "__main__":
    sys.exit(main())
