"""The operator's decisions about principals: suspend, restore, and set the allow-list and rate
limit. Every one is a credential event, with the actor and the session.

- **Suspend** is the kill switch: the principal is refused a token, and every call with a token it already holds is
  refused DENY [SUSPENDED] on its next call (the check reads the principal on every call; nothing to revoke).
  A compromise is answered by suspending first, then rotating its secret (`scripts/agents.py rotate`).
- **Restore** makes it active again; a rotated secret stays rotated.
- **Policy** sets `allowed_products` (product ids or product lines in the catalog) and `rate_limit` ({limit, window:
  minute}). The allow-list is checked after the application's grant, so it only narrows: an entry the application
  holds no grant for gives nothing. An agent always keeps both (the schema requires them).

**Register** an agent under an application: its identity and policy, a credential, the secret delivered
to its secret store (never shown). **Rotate** its secret: routine keeps the previous one for a grace window; compromise
ends it at once, and only once the agent is suspended. Both credential events.

The demo's baseline (`session.baseline`) reloads the seeded principals, so a session's suspensions and policy changes
don't outlive it. It records only what it changes: `restored` for a principal it brings back
from suspension, `policy_changed` for one whose allow-list or rate limit it puts back; nothing for the rest. It never
touches credential_events otherwise: a suspension disappears as a state and stays as a record.
"""

from __future__ import annotations

import re
from datetime import datetime

from services.answer import auth
from services.desk.catalog import DeskError, schema_problems

FIELDS = ("allowed_products", "rate_limit")
MAX_RATE = 10_000


def _principal(db, principal_id: str) -> dict:
    p = db["buyers"].find_one({"buyer_id": principal_id, "kind": "principal"}, {"_id": 0})
    if p is None:
        raise DeskError(404, f"No principal {principal_id}.", field="principal_id")
    return p


def suspend(db, principal_id: str, body: dict, actor: str, session: str, now: datetime) -> dict:
    p = _principal(db, principal_id)
    if p.get("status") == "suspended":
        raise DeskError(409, f"{principal_id} is already suspended.")
    reason = str(body.get("reason") or "").strip() or "suspended by the operator"
    db["buyers"].update_one({"buyer_id": principal_id, "kind": "principal"}, {"$set": {"status": "suspended"}})
    ev = auth.event(db, "suspended", principal_id, now, actor=actor, reason=reason[:500], session_id=session,
                    application_id=p.get("application_id"))
    return {"ok": True, "principal_id": principal_id, "status": "suspended", "event_id": ev["event_id"]}


def restore(db, principal_id: str, body: dict, actor: str, session: str, now: datetime) -> dict:
    p = _principal(db, principal_id)
    if p.get("status") == "active":
        raise DeskError(409, f"{principal_id} is active.")
    reason = str(body.get("reason") or "").strip() or "restored by the operator"
    db["buyers"].update_one({"buyer_id": principal_id, "kind": "principal"}, {"$set": {"status": "active"}})
    ev = auth.event(db, "restored", principal_id, now, actor=actor, reason=reason[:500], session_id=session,
                    application_id=p.get("application_id"))
    return {"ok": True, "principal_id": principal_id, "status": "active", "event_id": ev["event_id"]}


def set_policy(db, principal_id: str, body: dict, actor: str, session: str, now: datetime) -> dict:
    """{allowed_products?, rate_limit?}: either or both; a field not given is left as it is."""
    p = _principal(db, principal_id)
    change = {}
    if "allowed_products" in body:
        allowed = body["allowed_products"]
        if not isinstance(allowed, list) or not all(isinstance(x, str) and x for x in allowed):
            raise DeskError(422, "allowed_products is a list of product ids or product lines.", field="allowed_products")
        allowed = list(dict.fromkeys(allowed))
        known = {d["product_id"] for d in db["products"].find({}, {"product_id": 1})} | \
                {d.get("product_line") for d in db["products"].find({}, {"product_line": 1}) if d.get("product_line")}
        unknown = [x for x in allowed if x not in known]
        if unknown:
            raise DeskError(422, f"Not in the catalog: {', '.join(unknown)}.", field="allowed_products")
        change["allowed_products"] = allowed
    if "rate_limit" in body:
        rl = body["rate_limit"]
        limit = rl.get("limit") if isinstance(rl, dict) else None
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= MAX_RATE or rl.get("window", "minute") != "minute":
            raise DeskError(422, f"rate_limit is {{limit: 1…{MAX_RATE:,}, window: minute}}.", field="rate_limit")
        change["rate_limit"] = {"limit": limit, "window": "minute"}
    if not change:
        raise DeskError(422, "Give allowed_products, rate_limit, or both.")
    after = {**p, **change}
    if problems := schema_problems("buyers", after):
        raise DeskError(422, problems[0])
    before = {k: p.get(k) for k in change}
    if before == change:
        return {"ok": True, "principal_id": principal_id, "unchanged": True, **change}
    db["buyers"].update_one({"buyer_id": principal_id, "kind": "principal"}, {"$set": change})
    ev = auth.event(db, "policy_changed", principal_id, now, actor=actor, session_id=session,
                    application_id=p.get("application_id"), detail={"before": before, "after": change})
    return {"ok": True, "principal_id": principal_id, "event_id": ev["event_id"], **change}


def reconcile_seeded(db, seeded: list[dict], actor: str, session: str, now: datetime) -> dict:
    """Before the baseline reloads `buyers`: an event for each seeded principal whose state the reload will change, and
    none for the others. {restored: [...], policy_reset: [...]}."""
    seeds = {b["buyer_id"]: b for b in seeded if b.get("kind") == "principal"}
    out = {"restored": [], "policy_reset": []}
    for p in db["buyers"].find({"kind": "principal", "buyer_id": {"$in": list(seeds)}}, {"_id": 0}):
        seed, pid = seeds[p["buyer_id"]], p["buyer_id"]
        if p.get("status") != seed.get("status") and seed.get("status") == "active":
            auth.event(db, "restored", pid, now, actor=actor, reason="the baseline: a session's suspension ends with it",
                       session_id=session, application_id=p.get("application_id"))
            out["restored"].append(pid)
        before = {k: p.get(k) for k in FIELDS if p.get(k) != seed.get(k)}
        if before:
            auth.event(db, "policy_changed", pid, now, actor=actor, session_id=session, application_id=p.get("application_id"),
                       reason="the baseline: a session's policy change ends with it",
                       detail={"before": before, "after": {k: seed.get(k) for k in before}})
            out["policy_reset"].append(pid)
    return {k: sorted(v) for k, v in out.items()}


# -- registration and rotation -------------------------------------------------------------------------------
ID = re.compile(r"^agent-[a-z0-9][a-z0-9-]{2,40}$")
ENVIRONMENTS = ("sandbox", "preproduction", "production")
GRACE_MIN_S, GRACE_MAX_S = 60, 7 * 24 * 3600


def _policy(db, body: dict, doc: dict) -> dict:
    """allowed_products and rate_limit from a request, validated as set_policy does, onto `doc`."""
    allowed = body.get("allowed_products")
    if not isinstance(allowed, list) or not all(isinstance(x, str) and x for x in allowed):
        raise DeskError(422, "allowed_products is a list of product ids or product lines.", field="allowed_products")
    known = {d["product_id"] for d in db["products"].find({}, {"product_id": 1})} | \
            {d.get("product_line") for d in db["products"].find({}, {"product_line": 1}) if d.get("product_line")}
    if unknown := [x for x in allowed if x not in known]:
        raise DeskError(422, f"Not in the catalog: {', '.join(unknown)}.", field="allowed_products")
    rl = body.get("rate_limit")
    limit = rl.get("limit") if isinstance(rl, dict) else None
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= MAX_RATE or rl.get("window", "minute") != "minute":
        raise DeskError(422, f"rate_limit is {{limit: 1…{MAX_RATE:,}, window: minute}}.", field="rate_limit")
    return {**doc, "allowed_products": list(dict.fromkeys(allowed)), "rate_limit": {"limit": limit, "window": "minute"}}


def register(db, body: dict, actor: str, session: str, now: datetime) -> dict:
    """An agent registered under an application: its identity and policy, a credential, the secret delivered to its
    secret store (never shown), a `registered` event. The desk registers agents; service principals are contracted
    clients, provisioned with their application."""
    from services.answer import credentials
    from services.governance.entitlement import STUDIO_APP

    pid = str(body.get("principal_id") or "").strip()
    if not ID.match(pid):
        raise DeskError(422, "principal_id is agent- then 3 to 41 lowercase letters, digits or hyphens.", field="principal_id")
    if db["buyers"].find_one({"buyer_id": pid}, {"_id": 1}):
        raise DeskError(409, f"{pid} is already registered.", field="principal_id")
    name = str(body.get("name") or "").strip()
    if not 1 <= len(name) <= 80:
        raise DeskError(422, "Give the agent a name (up to 80 characters).", field="name")
    app_id = str(body.get("application_id") or "")
    app = db["buyers"].find_one({"buyer_id": app_id, "kind": "application", "status": "active"}, {"_id": 0})
    if app is None or app_id == STUDIO_APP:
        raise DeskError(422, f"{app_id!r} is not an application an agent can act for.", field="application_id")
    purpose = body.get("purpose")
    purposes = {d.get("purpose") for d in db["products"].find({}, {"purpose": 1})} - {None}
    if purpose not in purposes:
        raise DeskError(422, f"purpose is one of {', '.join(sorted(purposes))}: an agent has one.", field="purpose")
    envs = body.get("environments")
    if not isinstance(envs, list) or not envs or any(e not in ENVIRONMENTS for e in envs):
        raise DeskError(422, "environments is a non-empty list of sandbox, preproduction, production.", field="environments")
    doc = _policy(db, body, {
        "buyer_id": pid, "kind": "principal", "principal_type": "agent", "name": name,
        "organisation_id": app.get("organisation_id"), "application_id": app_id, "purposes": [purpose],
        "environments": [e for e in ENVIRONMENTS if e in envs], "status": "active",
        "registered": {"at": now, "by": actor, "session_id": session}})
    if problems := schema_problems("buyers", doc):
        raise DeskError(422, problems[0])
    out = credentials.register(db, doc, now, actor, session)
    return {"ok": True, **out, "delivered": "to the agent's secret store (never shown)"}


def rotate(db, principal_id: str, body: dict, actor: str, session: str, now: datetime) -> dict:
    """A new secret, delivered to the agent's secret store. Routine: the previous secret keeps working for the grace
    window. Compromise: it ends now, and only once the principal is suspended (suspend first, then rotate)."""
    from services.answer import credentials

    p = _principal(db, principal_id)
    mode = body.get("mode", "routine")
    if mode not in credentials.MODES:
        raise DeskError(422, "mode is routine or compromise.", field="mode")
    if mode == "compromise" and p.get("status") != "suspended":
        raise DeskError(409, "Suspend first: a compromised secret's issued tokens live up to 10 minutes; suspension "
                             "stops them on the next call, then rotation stops new ones.", field="mode")
    grace = body.get("grace_s", credentials.GRACE_S)
    if mode == "routine" and (not isinstance(grace, int) or isinstance(grace, bool) or not GRACE_MIN_S <= grace <= GRACE_MAX_S):
        raise DeskError(422, f"grace_s is {GRACE_MIN_S} to {GRACE_MAX_S:,} seconds.", field="grace_s")
    try:
        out = credentials.rotate(db, principal_id, now, actor=actor, mode=mode, grace_s=grace, session_id=session,
                                 reason=str(body.get("reason") or f"{mode} rotation at the desk")[:500])
    except LookupError as e:
        raise DeskError(409, str(e)) from None
    return {"ok": True, **out, "delivered": "to the agent's secret store (never shown)"}


def remove(db, principal_id: str, body: dict, actor: str, session: str, now: datetime) -> dict:
    """An agent registered at the desk, removed: its principal and credential go, its secret leaves the store; its
    receipts and credential events stay. A seeded principal is the seed files' to change, not the desk's."""
    from services.answer import credentials

    p = _principal(db, principal_id)
    if not p.get("registered"):
        raise DeskError(409, f"{principal_id} is seeded, not registered at the desk: suspend it instead.")
    credentials.deregister(db, principal_id, now, actor, session, str(body.get("reason") or "removed at the desk")[:500])
    return {"ok": True, "principal_id": principal_id, "removed": True}


def deregister_registered(db, actor: str, session: str, now: datetime) -> list[str]:
    """The baseline: every principal registered at the desk goes (a session leaves no principal behind)."""
    from services.answer import credentials

    out = []
    for p in db["buyers"].find({"kind": "principal", "registered": {"$exists": True}}, {"_id": 0, "buyer_id": 1}):
        credentials.deregister(db, p["buyer_id"], now, actor, session, "the baseline: a session's registration ends with it")
        out.append(p["buyer_id"])
    return sorted(out)
