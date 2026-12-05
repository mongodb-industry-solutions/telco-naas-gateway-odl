"""Who may call a product, in which environment, for which numbers.

One rule for the answer service, the subscriptions API and every delivery. A product's status gates the environments:

  status      sandbox                                   preproduction                     production
  draft       —                                         —                                 —
  validated   app-studio-test only (studio-default),    —                                 —
              whitelisted numbers
  sandbox     any active application (sandbox-default)  —                                 —
  certified   as sandbox                                approved test-only grant,         —
                                                        whitelisted numbers
  live        as sandbox                                as certified                      a grant; all numbers

- **Published.** A product nobody may see (draft; validated for anyone but the operator's own test application) is not
  published: callers get the gateway's unreceipted 404, as for an unknown product.
- **An explicit grant beats an implicit one** (a sandbox grant may carry the buyer's refuse_if_stale).
- **The implicit entitlements are sentinels, not references** (`grant_id: sandbox-default`, `studio-default`): the only
  grants that don't exist as documents. Their quota is the product's `quota_default`, else 100 a day, counted per
  (application, product) under its own key.
- **The number rule**: preproduction and the operator's test answer only for whitelisted numbers
  (`line_whitelist`: the narrative set, by subscriber id and number hash, never a number). Another number is refused with
  the generic 403 on the wire and `DENY [LINE_NOT_WHITELISTED]` on the receipt. Sandbox answers for any number in the
  estate (every number is synthetic); live for all.
- **Retirement** is designed, not built: a retired or quarantined product is not published here yet.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

STUDIO_APP = "app-studio-test"  # the operator's own test application (Studio (operator test)); never a buyer
SANDBOX_DEFAULT, STUDIO_DEFAULT = "sandbox-default", "studio-default"
IMPLICIT_QUOTA = {"limit": 1000, "window": "day"}
PUBLISHED = ("sandbox", "certified", "live")
OPEN = {  # environment -> statuses it is open in (validated: the studio application only)
    "sandbox": ("validated", "sandbox", "certified", "live"),
    "preproduction": ("certified", "live"),
    "production": ("live",),
}


@dataclass(frozen=True)
class Entitlement:
    grant: dict | None          # the explicit grant, or the implicit one (grant_id a sentinel); None when refused
    whitelist: bool = False     # the number rule applies: only whitelisted lines
    reason: str | None = None   # the receipt's refusal reason when grant is None (ENTITLEMENT)

    @property
    def implicit(self) -> bool:
        return bool(self.grant) and self.grant["grant_id"] in (SANDBOX_DEFAULT, STUDIO_DEFAULT)


def published(product: dict, application_id: str | None) -> bool:
    """Whether the caller may know the product exists: not a draft; validated only for the operator's test application."""
    status = product.get("status")
    return status in PUBLISHED or (status == "validated" and application_id == STUDIO_APP)


def find_grant(db, application_id: str, product_id: str, environment: str, now: datetime) -> dict | None:
    """The application's explicit grant for the product in that environment, active and valid now."""
    return db["grants"].find_one({
        "application_id": application_id, "product_id": product_id, "environment": environment, "status": "active",
        "valid_from": {"$lte": now}, "$or": [{"valid_to": {"$exists": False}}, {"valid_to": None}, {"valid_to": {"$gt": now}}],
    }, {"_id": 0})


def implicit(product: dict, application_id: str, environment: str, sentinel: str) -> dict:
    """An implicit entitlement as the services read a grant: the sentinel id, the product's purpose, a test-only quota
    counted under its own key per (application, product)."""
    quota = dict(product.get("quota_default") or IMPLICIT_QUOTA)
    return {"grant_id": sentinel, "application_id": application_id, "product_id": product["product_id"],
            "environment": environment, "purpose": product.get("purpose"), "status": "active", "test_only": True,
            "quota": {"limit": int(quota["limit"]), "window": quota["window"]},
            "quota_key": f"{sentinel}|{application_id}|{product['product_id']}", "implicit": True}


def entitle(db, product: dict, application_id: str, environment: str, now: datetime) -> Entitlement:
    """The table above, for one call or one delivery."""
    status = product.get("status")
    if status not in OPEN.get(environment, ()):
        return Entitlement(None, reason="ENTITLEMENT")
    if status == "validated":  # the operator's own test, in sandbox, on whitelisted lines
        if application_id == STUDIO_APP:
            return Entitlement(implicit(product, application_id, environment, STUDIO_DEFAULT), whitelist=True)
        return Entitlement(None, reason="ENTITLEMENT")
    grant = find_grant(db, application_id, product["product_id"], environment, now)
    if environment == "sandbox":  # a public beta: any registered application
        return Entitlement(grant or implicit(product, application_id, environment, SANDBOX_DEFAULT))
    if grant is None:
        return Entitlement(None, reason="ENTITLEMENT")
    return Entitlement(grant, whitelist=environment == "preproduction")


def whitelisted(db, msisdn_hash: str | None) -> bool:
    return bool(msisdn_hash) and db["line_whitelist"].find_one({"msisdn_hash": msisdn_hash}, {"_id": 1}) is not None
