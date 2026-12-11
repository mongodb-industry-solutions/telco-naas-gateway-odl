"""The gateway's principals' credentials.

Usage (from the repo root):
  make agents-env                   = uv run python scripts/agents.py provision
  uv run python scripts/agents.py status
  uv run python scripts/agents.py rotate <principal>

provision: the signing key (.demo/gateway-keys.json) if missing, and a client credential for every active principal
           in buyers: the secret to .demo/agents.json (gitignored), only its scrypt hash to `credentials`, a
           `provisioned` or `rotated` credential event each (services/answer/credentials.py). Idempotent; secrets are
           never printed. Needs MONGODB_URI (the writing credential) in .env. Run `make seed` first for new principals.
status:    which principals have a credential, a secret on this machine, and whether the two match.
rotate:    a new secret for one principal, delivered to the store (a `rotated` credential event). --mode compromise (the
           default here) ends the old one at once: after a compromise, suspend the principal at the desk first.
           --mode routine keeps the old one working for the grace window (15 minutes in the demo).
Exit codes: 0 done · 2 configuration.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def database():
    from pymongo import MongoClient

    from sim.kafka import load_env

    load_env()
    if not os.environ.get("MONGODB_URI"):
        print("agents: MONGODB_URI is missing in .env (see env.example)", file=sys.stderr)
        return None
    return MongoClient(os.environ["MONGODB_URI"], tz_aware=True, appname="agent-gateway-demo/agents")[
        os.environ.get("MONGODB_DB", "gateway")]


def provision() -> int:
    from services.answer import credentials

    db = database()
    if db is None:
        return 2
    credentials.ensure_indexes(db)
    out = credentials.provision(db, datetime.now(timezone.utc))
    print(f"agents: signing key {out['key']} ({credentials.auth.keys_path()})")
    for kind in ("provisioned", "rotated", "unchanged"):
        if out[kind]:
            print(f"  {kind:<11} {', '.join(out[kind])}")
    print(f"  secrets in {credentials.secrets_path()} (never printed)")
    return 0


def status() -> int:
    from services.answer import auth, credentials

    db = database()
    if db is None:
        return 2
    store = credentials.read_secrets()
    creds = {c["client_id"]: c for c in db["credentials"].find({}, {"_id": 0})}
    print(f"agents: signing key {'present' if auth.keys_path().exists() else 'MISSING'} ({auth.keys_path()})")
    for p in db["buyers"].find({"kind": "principal"}, {"_id": 0, "buyer_id": 1, "principal_type": 1, "status": 1}):
        cid, cred = p["buyer_id"], creds.get(p["buyer_id"])
        state = ("no credential" if cred is None else "no secret here" if cid not in store
                 else "ok" if auth.verify_secret(store[cid], cred["secret_hash"]) else "secret doesn't match")
        print(f"  {cid:<28} {p.get('principal_type', '?'):<10} {p.get('status', '?'):<10} {state}")
    return 0


def rotate(principal: str, mode: str = "compromise") -> int:
    from services.answer import credentials

    db = database()
    if db is None:
        return 2
    try:
        out = credentials.rotate(db, principal, datetime.now(timezone.utc), mode=mode)
    except LookupError as e:
        print(f"agents: {e}", file=sys.stderr)
        return 2
    grace = f"; the old secret works until {out['previous_valid_until']}" if out["previous_valid_until"] else "; the old secret no longer works"
    print(f"agents: {principal} rotated, {mode} ({out['event_id']}){grace}; the new secret is in {credentials.secrets_path()} (never printed)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agents", description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("provision", "status", "rotate"))
    parser.add_argument("principal", nargs="?", help="rotate: the principal (its client id)")
    parser.add_argument("--mode", choices=("compromise", "routine"), default="compromise", help="rotate: see above")
    args = parser.parse_args(argv)
    if args.command == "rotate":
        if not args.principal:
            parser.error("rotate needs the principal")
        return rotate(args.principal, args.mode)
    return provision() if args.command == "provision" else status()


if __name__ == "__main__":
    sys.exit(main())
