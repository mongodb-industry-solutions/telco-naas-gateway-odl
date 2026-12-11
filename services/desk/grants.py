"""Access to products beyond the sandbox: requested, approved and granted at the desk.

Sandbox is a public beta (sandbox-default). Preproduction and production need a grant document, and every one is made
here, audited as a product_events entry:

- **An access request** (an application asks to test in preproduction): a `test_only` preproduction grant, `pending`
  until the operator approves it. The application can't call with it until then; `find_grant` reads `active` only.
  Approved, it answers for whitelisted lines only (the number rule) and is never billed.
- **Approve** turns a pending request `active`, from the moment of approval.
- **A production grant** is the operator's commercial decision: application, tier, quota and rating, for a live
  product. It is billed per the product's Offer (or the rating profile given here).

Grants made here carry the session they were made in. `session.baseline` withdraws them, except those on a kept line
(kept with it): a demo session leaves no access behind. A partner's TMF931 order makes grants through its own
door, with `origin: tmf931:<orderId>`.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from services.desk.catalog import DeskError, checked, event
from services.governance.entitlement import IMPLICIT_QUOTA, OPEN, STUDIO_APP

WINDOWS = ("minute", "hour", "day")
RATING = {"per_call": "per-call", "per_successful_answer": "per-successful-answer", "per_acknowledged_delivery": "per-acknowledged-delivery"}


def _application(db, application_id: str) -> dict:
    app = db["buyers"].find_one({"buyer_id": application_id, "kind": "application", "status": "active"}, {"_id": 0})
    if app is None:
        raise DeskError(422, f"{application_id!r} is not an active application in the registry.", field="application_id")
    if application_id == STUDIO_APP:
        raise DeskError(422, "The Studio's test application is the operator's own: it never holds a buyer's grant.",
                        field="application_id")
    return app


def _product(db, product_id: str) -> dict:
    product = db["products"].find_one({"product_id": product_id}, {"_id": 0})
    if product is None:
        raise DeskError(404, f"No product {product_id}.", field="product_id")
    return product


def _grant_id(application_id: str, product_id: str, environment: str) -> str:
    short = {"preproduction": "pre", "production": "prod"}[environment]
    return f"g-{application_id.removeprefix('app-')}-{product_id}-{short}-{uuid.uuid4().hex[:6]}"


def _open(db, application_id: str, product_id: str, environment: str) -> dict | None:
    return db["grants"].find_one({"application_id": application_id, "product_id": product_id, "environment": environment,
                                  "status": {"$in": ["active", "pending"]}}, {"_id": 0})


def request_access(db, body: dict, actor: str, session: str, now: datetime) -> dict:
    """An application asks to test the product in preproduction: a pending test-only grant, awaiting approval."""
    application_id, product_id = str(body.get("application_id") or ""), str(body.get("product_id") or "")
    app = _application(db, application_id)
    product = _product(db, product_id)
    if product.get("status") not in OPEN["preproduction"]:
        raise DeskError(409, f"{product['name']} is {product.get('status')}: preproduction opens when it is certified.")
    if product.get("delivery") == "action":
        raise DeskError(409, "Action products are granted with their fulfilment, not here.")
    held = _open(db, application_id, product_id, "preproduction")
    if held is not None:
        raise DeskError(409, f"{application_id} already has a {held['status']} preproduction grant for {product['name']}.")
    quota = dict(product.get("quota_default") or IMPLICIT_QUOTA)
    grant = {"grant_id": _grant_id(application_id, product_id, "preproduction"), "application_id": application_id,
             "product_id": product_id, "environment": "preproduction", "test_only": True, "purpose": product["purpose"],
             "status": "pending", "valid_from": now, "quota": {"limit": int(quota["limit"]), "window": quota["window"]},
             "origin": "access_request", "requested_at": now, "requested_by": actor, "session_id": session,
             **({"partner_id": app["partner_id"]} if app.get("partner_id") else {})}
    db["grants"].insert_one(checked("grants", grant))
    event(db, product, "access_requested", actor, session, now, step="release",
          detail={"application_id": application_id, "grant_id": grant["grant_id"], "environment": "preproduction"})
    return {"ok": True, "grant_id": grant["grant_id"], "status": "pending", "product_id": product_id}


def approve(db, grant_id: str, actor: str, session: str, now: datetime) -> dict:
    """The operator approves a pending access request: active from now, for whitelisted lines, never billed."""
    grant = db["grants"].find_one({"grant_id": grant_id}, {"_id": 0})
    if grant is None:
        raise DeskError(404, f"No grant {grant_id}.")
    if grant["status"] != "pending":
        raise DeskError(409, f"{grant_id} is {grant['status']}: only a pending request is approved.")
    product = _product(db, grant["product_id"])
    if product.get("status") not in OPEN[grant["environment"]]:
        raise DeskError(409, f"{product['name']} is {product.get('status')}: it is no longer open in {grant['environment']}.")
    after = {**grant, "status": "active", "valid_from": now, "decided_at": now, "decided_by": actor}
    db["grants"].replace_one({"grant_id": grant_id}, checked("grants", after))
    event(db, product, "grant_approved", actor, session, now, step="release",
          detail={"application_id": grant["application_id"], "grant_id": grant_id, "environment": grant["environment"]})
    return {"ok": True, "grant_id": grant_id, "status": "active"}


def quota_for(product: dict, given: dict | None) -> dict:
    """A production quota: the one given, else the product's default; 1 to 10M calls per minute, hour or day."""
    q = given or product.get("quota_default") or IMPLICIT_QUOTA
    try:
        limit = int(q.get("limit"))
    except (TypeError, ValueError, AttributeError):
        raise DeskError(422, "A quota is a whole number of calls per window.", field="quota") from None
    if limit < 1 or limit > 10_000_000 or q.get("window") not in WINDOWS:
        raise DeskError(422, f"A quota is 1 to 10,000,000 calls per {', '.join(WINDOWS)}.", field="quota")
    return {"limit": limit, "window": q["window"]}


def rating_for(product: dict, given: str | None) -> str:
    """How production calls are rated: the profile given, else the product's, else its Offer's unit."""
    unit = (product.get("price") or {}).get("unit")
    profile = given or product.get("rating_profile") or RATING.get(unit)
    if profile not in (*RATING.values(), "non-billable"):
        raise DeskError(422, f"A rating profile is one of {', '.join(RATING.values())} or non-billable.", field="rating_profile")
    return profile


def production_refusal(db, app: dict, product: dict) -> str | None:
    """Why an application can't be given production access to a product now, or None (the desk's form and a partner's
    order ask the same questions)."""
    if product.get("delivery") == "action":
        return "Action products are granted with their fulfilment, not here."
    if product.get("status") != "live":
        return f"{product['name']} is {product.get('status')}: production access is granted on a live product."
    held = _open(db, app["buyer_id"], product["product_id"], "production")
    if held is not None:
        return f"{app['buyer_id']} already has a production grant for {product['name']} ({held['grant_id']})."
    return None


def production_grant(db, app: dict, product: dict, quota: dict, profile: str, origin: str, actor: str, session: str,
                     now: datetime) -> dict:
    """An active production grant, inserted (the caller has asked production_refusal and records the decision)."""
    grant = {"grant_id": _grant_id(app["buyer_id"], product["product_id"], "production"), "application_id": app["buyer_id"],
             "product_id": product["product_id"], "environment": "production", "test_only": False, "purpose": product["purpose"],
             "status": "active", "valid_from": now, "quota": quota, "rating_profile": profile, "origin": origin,
             "decided_at": now, "decided_by": actor, "session_id": session,
             **({"partner_id": app["partner_id"]} if app.get("partner_id") else {})}
    db["grants"].insert_one(checked("grants", grant))
    return grant


def grant_production(db, body: dict, actor: str, session: str, now: datetime) -> dict:
    """The operator grants an application production access to a live product: quota and rating; billed."""
    application_id, product_id = str(body.get("application_id") or ""), str(body.get("product_id") or "")
    app = _application(db, application_id)
    product = _product(db, product_id)
    refusal = production_refusal(db, app, product)
    if refusal:
        raise DeskError(409, refusal)
    grant = production_grant(db, app, product, quota_for(product, body.get("quota")), rating_for(product, body.get("rating_profile")),
                             "desk", actor, session, now)
    event(db, product, "grant_created", actor, session, now, step="release",
          detail={"application_id": application_id, "grant_id": grant["grant_id"], "environment": "production",
                  "quota": grant["quota"], "rating_profile": grant["rating_profile"]})
    return {"ok": True, "grant_id": grant["grant_id"], "status": "active", "product_id": product_id}


def for_line(db, product_ids: list[str]) -> list[dict]:
    """The grants on a line's products beyond the sandbox, pending first (the Release page's access list)."""
    rows = list(db["grants"].find({"product_id": {"$in": product_ids}, "environment": {"$in": ["preproduction", "production"]}},
                                  {"_id": 0}))
    return sorted(rows, key=lambda g: (g["status"] != "pending", g["environment"], g["application_id"]))
