"""The principals' credentials and the gateway's signing key: made once, kept, re-made when lost.

`provision(db, now)` gives every active principal in `buyers` a client credential: a fresh secret, written to the
secrets file (`.demo/agents.json`, gitignored; AGW_AGENT_SECRETS overrides the path) and only its scrypt hash to
`credentials`. A principal whose stored hash still matches its secret is left alone; one whose secret is missing or
no longer matches is rotated (the hash replaced, `rotated_at` set). Each change is a credential event (`provisioned`
or `rotated`). The signing key (`.demo/gateway-keys.json`) is made if missing and otherwise never touched: replacing
it would end every issued token at once.

Run by `make agents-env` (scripts/agents.py), and by the launchers before the answer service starts. Secrets are
never printed.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from pathlib import Path

from services.answer import auth

ACTOR = "scripts/agents.py provision"
COMMENT = ("The gateway's principals' client secrets (gitignored). The database keeps only their "
           "scrypt hashes. Never committed, never printed; re-made by make agents-env when lost.")


def secrets_path() -> Path:
    if os.environ.get("AGW_AGENT_SECRETS"):
        return Path(os.environ["AGW_AGENT_SECRETS"])
    return auth.demo_dir() / "agents.json"


def read_secrets(path: Path | None = None) -> dict:
    path = path or secrets_path()
    try:
        return dict(json.loads(path.read_text(encoding="utf-8")).get("clients") or {})
    except (OSError, ValueError):
        return {}


def secret_for(client_id: str, path: Path | None = None) -> str | None:
    return read_secrets(path).get(client_id)


def _write(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def ensure_keys(path: Path | None = None) -> bool:
    """The signing key, made if missing. True if made now."""
    path = path or auth.keys_path()
    if path.exists():
        return False
    _write(path, {"_comment": "The gateway's token-signing key (ES256; gitignored). Its public half is served at "
                              "/.well-known/jwks.json. Replacing it ends every issued token.", **auth.generate_keys()})
    return True


def provision(db, now: datetime, secrets_file: Path | None = None, keys_file: Path | None = None,
              actor: str = ACTOR) -> dict:
    """{key: made|kept, provisioned: [...], rotated: [...], unchanged: [...]}."""
    made_key = ensure_keys(keys_file)
    path = secrets_file or secrets_path()
    store = read_secrets(path)
    principals = list(db["buyers"].find({"kind": "principal", "status": "active"}, {"_id": 0, "buyer_id": 1}))
    creds = {c["client_id"]: c for c in db["credentials"].find(
        {"client_id": {"$in": [p["buyer_id"] for p in principals]}}, {"_id": 0})}
    out = {"key": "made" if made_key else "kept", "provisioned": [], "rotated": [], "unchanged": []}
    changes = []
    for p in principals:
        cid = p["buyer_id"]
        cred, secret = creds.get(cid), store.get(cid)
        if cred and secret and cred.get("status") == "active" and auth.verify_secret(secret, cred["secret_hash"]):
            out["unchanged"].append(cid)
            continue
        store[cid] = auth.new_secret()
        changes.append((cid, cred))
    if changes:  # the secrets first: a failure after this leaves a mismatch, which the next run rotates
        _write(path, {"_comment": COMMENT, "clients": store})
    for cid, cred in changes:
        h = auth.hash_secret(store[cid])
        if cred is None:
            db["credentials"].insert_one({"client_id": cid, "principal_id": cid, "secret_hash": h, "status": "active",
                                          "created_at": now})
            auth.event(db, "provisioned", cid, now, actor=actor)
            out["provisioned"].append(cid)
        else:
            db["credentials"].update_one({"client_id": cid}, {"$set": {"secret_hash": h, "status": "active", "rotated_at": now}})
            auth.event(db, "rotated", cid, now, actor=actor, reason="the secret was missing or no longer matched")
            out["rotated"].append(cid)
    return out


GRACE_S = 15 * 60  # a routine rotation's grace window in the demo; a deployment's is days, matched to its rollout
MODES = ("routine", "compromise")


def deliver(client_id: str, secret: str | None, path: Path | None = None) -> None:
    """The secret into the caller's secret store, machine to machine: here `.demo/agents.json`, standing in
    for an agent platform's secret store or a vault. Never returned, printed or shown. None removes it."""
    path = path or secrets_path()
    store = read_secrets(path)
    if secret is None:
        store.pop(client_id, None)
    else:
        store[client_id] = secret
    _write(path, {"_comment": COMMENT, "clients": store})


def rotate(db, client_id: str, now: datetime, secrets_file: Path | None = None, actor: str = "scripts/agents.py rotate",
           reason: str = "rotated by the operator", mode: str = "compromise", grace_s: int = GRACE_S,
           session_id: str | None = None) -> dict:
    """A new secret for one principal, delivered to its secret store. `routine`: the previous one keeps working for
    `grace_s`, so the agent switches without a failed call. `compromise`: the previous one ends at once; tokens already
    issued live out their TOKEN_TTL_S, which is why a compromise is answered by suspending first."""
    if mode not in MODES:
        raise ValueError(f"mode is {' or '.join(MODES)}")
    cred = db["credentials"].find_one({"client_id": client_id}, {"_id": 0})
    if cred is None:
        raise LookupError(f"no credential for {client_id}: run make agents-env")
    secret = auth.new_secret()
    deliver(client_id, secret, secrets_file)
    update = {"$set": {"secret_hash": auth.hash_secret(secret), "status": "active", "rotated_at": now}}
    until = now + timedelta(seconds=grace_s) if mode == "routine" else None
    if until is not None:
        update["$set"]["previous"] = {"secret_hash": cred["secret_hash"], "valid_until": until}
    else:
        update["$unset"] = {"previous": ""}
    db["credentials"].update_one({"client_id": client_id}, update)
    ev = auth.event(db, "rotated", client_id, now, actor=actor, reason=reason, session_id=session_id,
                    detail={"mode": mode, "previous_valid_until": until.isoformat() if until else None})
    return {"client_id": client_id, "event_id": ev["event_id"], "mode": mode,
            "previous_valid_until": until.isoformat() if until else None}


def register(db, principal: dict, now: datetime, actor: str, session_id: str, secrets_file: Path | None = None) -> dict:
    """A principal registered at the desk: its buyers document (validated by the caller), a credential,
    the secret delivered to the store, and a `registered` credential event carrying its policy."""
    secret = auth.new_secret()
    deliver(principal["buyer_id"], secret, secrets_file)
    db["buyers"].insert_one(principal)
    db["credentials"].insert_one({"client_id": principal["buyer_id"], "principal_id": principal["buyer_id"],
                                  "secret_hash": auth.hash_secret(secret), "status": "active", "created_at": now})
    ev = auth.event(db, "registered", principal["buyer_id"], now, actor=actor, session_id=session_id,
                    application_id=principal.get("application_id"),
                    detail={k: principal.get(k) for k in ("principal_type", "purposes", "environments", "allowed_products", "rate_limit")})
    return {"principal_id": principal["buyer_id"], "event_id": ev["event_id"]}


def deregister(db, principal_id: str, now: datetime, actor: str, session_id: str, reason: str,
               secrets_file: Path | None = None) -> None:
    """The baseline's undo of a registration: the principal and its credential go, its secret leaves the store; its
    receipts and credential events stay (append-only)."""
    p = db["buyers"].find_one({"buyer_id": principal_id, "kind": "principal"}, {"_id": 0, "application_id": 1})
    db["buyers"].delete_one({"buyer_id": principal_id, "kind": "principal"})
    db["credentials"].delete_one({"client_id": principal_id})
    deliver(principal_id, None, secrets_file)
    auth.event(db, "deregistered", principal_id, now, actor=actor, session_id=session_id, reason=reason,
               application_id=(p or {}).get("application_id"))


def ensure_indexes(db) -> None:
    db["credentials"].create_index("client_id", unique=True, name="client_id_1")
    db["credential_events"].create_index("event_id", unique=True, name="event_id_1")
    db["credential_events"].create_index([("principal_id", 1), ("at", -1)], name="principal_at")
