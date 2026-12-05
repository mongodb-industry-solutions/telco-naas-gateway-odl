"""The partner's door: TMF931 Open Gateway Onboarding and Ordering v5.2.1 (contracts/tmf931/v5.2.1/SOURCE.md).

A channel partner (Lattice) orders a live product for one of the applications it routes, and the order makes the
grant: the same production grant the desk's form makes, with `origin: tmf931:<orderId>` and the partner carried, so
the answer service rates the application's calls per the Offer and names the partner on each receipt.

- **The order** (`POST /apiProductOrder`) is validated against the imported definition: `ApiProductOrder_FVO`, and each
  order item against the schema its `@type` names (the spec's discriminators). Each `ApiProductOrderItemAdd` is decided
  at once, completed (a grant) or rejected with its reason:
  - the offering is a live product in the catalog, not an action product;
  - the target application is one of this partner's;
  - the purpose, if stated, is the product's declared purpose;
  - and the application doesn't already hold production access.
  Modify and delete items are valid TMF931 and rejected with their reason: not served in the demo.
  The answer is 201, the order `acknowledged` with each item's state (the spec's own example). The order is recorded
  in `partner_orders`, and each item is a product_events entry on its product (`order_received`).
- **The partner is told** with `ApiProductOrderStateChangeEvent` (the order `completed`, `rejected` or `partial`),
  posted to its listener, `{order_callback}/listener/apiProductOrderStateChangeEvent`. As the emission service does
  with callbacks, it is sent to the simulated partner sink (PARTNER_SINK_URL) at the listener's path; without a sink
  nothing leaves the machine, and the order records that it wasn't sent.
- **The inventory** (`GET /apiProduct`): what the partner holds through its orders, one ApiProduct per grant an order
  made, linked to its order item. TMF931's apiProduct is TMF637 inventory, not a catalog; what may be ordered is a
  ProductOffering (TMF620), which isn't in this suite.

The partner names itself in `X-Channel-Partner`, a simulation marker: in a deployment the ingress authenticates the
partner's client. Errors are TMF Error documents.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable
from datetime import datetime
from urllib.parse import urlparse

from services.desk import grants, tmfspec
from services.desk.catalog import checked, event
from sim.kafka import REPO_ROOT

SPEC_PATH = REPO_ROOT / "contracts" / "tmf931" / "v5.2.1" / "TMF931-Open_Gateway_Operate_API_Onboarding_and_Ordering-v5.2.1.oas.yaml"
BASE = "/tmf-api/openGatewayOperateAPIOnboardingAndOrdering/v5"  # apiRoot = /tmf-api, as the spec's examples read it
LISTENER = "/listener/apiProductOrderStateChangeEvent"
PARTNER_HEADER = "x-channel-partner"
ADD = "ApiProductOrderItemAdd"
ITEM_TYPES = {ADD: "add", "ApiProductOrderItemModify": "modify", "ProductOrderItemDelete": "delete"}
REASONS = {400: "Bad Request", 401: "Unauthorized", 403: "Forbidden", 404: "Not Found"}

Post = Callable[[str, dict], int]  # (url, body) -> HTTP status
SinkUrl = Callable[[], str | None]  # where the simulated partner sink is, if anywhere


class TmfError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message

    def body(self) -> dict:
        return {"@type": "Error", "code": f"ERR{self.status}", "reason": REASONS.get(self.status, "Error"),
                "message": self.message, "status": str(self.status)}


# -- the contract -----------------------------------------------------------------------------------------------------

def spec() -> dict:
    return tmfspec.spec(SPEC_PATH)


def problems(instance, name: str) -> list[str]:
    """Where `instance` breaks TMF931's schema `name` (with its discriminators), as short sentences; [] if valid."""
    return [p.replace("(the document)", "(the order)") for p in tmfspec.problems(SPEC_PATH, instance, name)]


# -- the partner ------------------------------------------------------------------------------------------------------

def partner_of(db, partner_id: str | None) -> dict:
    if not partner_id:
        raise TmfError(401, "The channel partner isn't identified (X-Channel-Partner): in a deployment the ingress "
                            "authenticates the partner's client.")
    partner = db["buyers"].find_one({"buyer_id": partner_id, "kind": "partner"}, {"_id": 0})
    if partner is None or partner.get("status") != "active":
        raise TmfError(403, f"{partner_id} is not an active channel partner of this operator.")
    return partner


def href(kind: str, ident: str) -> str:
    return f"{BASE}/{kind}/{ident}"


# -- the order --------------------------------------------------------------------------------------------------------

def _terms(item: dict) -> list[dict]:
    out = []
    for t in item.get("approvedProductOfferingTermOrCondition") or []:
        row = {"spec_ref": str((t.get("productOfferingTermOrConditionSpecRef") or {}).get("id") or "")}
        if t.get("applicationLegalBasisForInputData"):
            row["legal_basis"] = t["applicationLegalBasisForInputData"]
        approved = (t.get("productOfferingTermOrConditionApproval") or {}).get("approvalDate")
        if approved:
            row["approved_at"] = str(approved)
        out.append(row)
    return out


def decide(db, item: dict, partner: dict, order_id: str, actor: str, session: str, now: datetime) -> dict:
    """One order item, decided: completed (with the grant it made) or rejected (with the reason)."""
    action = ITEM_TYPES.get(item.get("@type"))
    row = {"item_id": str(item.get("id") or ""), "action": action or "unknown", "state": "rejected"}
    if action != "add":
        row["state_reason"] = (f"{item.get('@type')} items aren't served in the demo: this operator takes add orders "
                               "(TMF931 v5.2.1)." if action else f"Unknown order item type {item.get('@type')!r}.")
        return row
    offering = str((item.get("productOffering") or {}).get("id") or "")
    action_body = item.get("productAction") or {}
    application_id = str((action_body.get("targetApplication") or {}).get("id") or "")
    row.update(product_id=offering, application_id=application_id, terms=_terms(item))
    if action_body.get("purpose"):
        row["purpose"] = action_body["purpose"]
    product = db["products"].find_one({"product_id": offering}, {"_id": 0})
    if product is None:
        row["state_reason"] = f"No product offering {offering!r} in the operator's catalog."
        return row
    row["product_name"] = product["name"]
    app = db["buyers"].find_one({"buyer_id": application_id, "kind": "application"}, {"_id": 0})
    if app is None or app.get("status") != "active":
        reason = f"Application {application_id!r} isn't onboarded with this operator."
    elif app.get("partner_id") != partner["buyer_id"]:
        reason = (f"{app['name']} isn't one of {partner['name']}'s applications: a partner orders for the applications "
                  "it routes.")
    elif row.get("purpose") and row["purpose"] != product["purpose"]:
        reason = f"The order's purpose {row['purpose']} isn't {product['name']}'s declared purpose, {product['purpose']}."
    else:
        reason = grants.production_refusal(db, app, product)
    if reason is None:
        grant = grants.production_grant(db, app, product, grants.quota_for(product, None), grants.rating_for(product, None),
                                        f"tmf931:{order_id}", actor, session, now)
        row.update(state="completed", grant_id=grant["grant_id"])
    else:
        row["state_reason"] = reason
    event(db, product, "order_received", actor, session, now, step="release",
          detail={"order_id": order_id, "partner_id": partner["buyer_id"], "application_id": application_id,
                  "item_id": row["item_id"], "state": row["state"], "environment": "production",
                  **({"grant_id": row["grant_id"]} if row.get("grant_id") else {"reason": row["state_reason"]})})
    return row


def order_state(items: list[dict]) -> str:
    states = {i["state"] for i in items}
    return "completed" if states == {"completed"} else "rejected" if states == {"rejected"} else "partial"


def place(db, body, partner_id: str | None, actor: str, session: str, now: datetime, sink: SinkUrl | None = None,
          post: Post | None = None) -> tuple[dict, dict]:
    """createApiProductOrder: (the 201 answer, the order as recorded). Raises TmfError for 400/401/403."""
    partner = partner_of(db, partner_id)
    if not isinstance(body, dict):
        raise TmfError(400, "An ApiProductOrder is a JSON object.")
    found = problems(body, "ApiProductOrder_FVO")
    if found:
        raise TmfError(400, f"The order doesn't comply with ApiProductOrder_FVO (TMF931 v5.2.1): {found[0]}")
    ids = [str(i.get("id")) for i in body["productOrderItem"]]
    if len(set(ids)) != len(ids):
        raise TmfError(400, "Each order item has its own id.")
    order_id = str(uuid.uuid4())
    actor = actor or f"{partner['name']} (TMF931)"
    items = [decide(db, item, partner, order_id, actor, session, now) for item in body["productOrderItem"]]
    order = {"order_id": order_id, "partner_id": partner["buyer_id"], "state": order_state(items), "received_at": now,
             "completed_at": now, "items": items, "actor": actor, "session_id": session}
    external = [str(x.get("id")) for x in body.get("externalId") or [] if x.get("id")]
    if external:
        order["external_id"] = external[0]
    if body.get("description"):
        order["description"] = str(body["description"])[:500]
    order["notified"] = notify(order, partner, now, (sink or sink_base)(), post or http_post)
    db["partner_orders"].insert_one(checked("partner_orders", order))
    return as_order(order, state="acknowledged"), order


# -- telling the partner ----------------------------------------------------------------------------------------------

def sink_base() -> str | None:
    return (os.environ.get("PARTNER_SINK_URL") or "").rstrip("/") or None


def http_post(url: str, body: dict, timeout_s: float = 5.0) -> int:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST", headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def state_change_event(order: dict, now: datetime) -> dict:
    """ApiProductOrderStateChangeEvent for the order's final state (the spec's example's shape)."""
    return {"@type": "ApiProductOrderStateChangeEvent", "@baseType": "Event", "eventId": f"evt-{uuid.uuid4().hex[:12]}",
            "eventTime": iso(now), "eventType": "ApiProductOrderStateChangeEvent", "timeOccurred": iso(now),
            "correlationId": order["order_id"], "domain": "Open Gateway Onboarding", "title": "ApiProductOrderStateChangeEvent",
            "description": f"The order is {order['state']}.",
            "event": {"productOrder": {"@type": "ApiProductOrder", "id": order["order_id"], "href": href("apiProductOrder", order["order_id"]),
                                       "state": order["state"], "completionDate": iso(order["completed_at"])}}}


def notify(order: dict, partner: dict, now: datetime, sink: str | None, post: Post) -> dict:
    """Post the state change to the partner's listener, through the simulated partner sink; what happened, recorded."""
    callback = partner.get("order_callback")
    if not callback:
        return {"status": None, "at": now, "reason": f"{partner['name']} has registered no TMF931 listener."}
    path = urlparse(callback).path.rstrip("/") + LISTENER
    if not sink:
        return {"status": None, "at": now, "path": path, "reason": "No partner sink is configured (PARTNER_SINK_URL): nothing leaves the machine."}
    try:
        status = post(sink.rstrip("/") + path, state_change_event(order, now))
    except OSError as e:
        return {"status": None, "at": now, "path": path, "reason": f"The partner's listener didn't answer ({type(e).__name__})."}
    return {"status": status, "at": now, "path": path}


# -- what the partner reads -------------------------------------------------------------------------------------------

def iso(ts) -> str:
    return ts.isoformat(timespec="milliseconds").replace("+00:00", "Z") if isinstance(ts, datetime) else str(ts)


def _offering(product_id: str, name: str | None) -> dict:
    return {"@type": "ProductOfferingRef", "id": product_id, **({"name": name} if name else {}),
            "@referredType": "OpenGatewayProductOffering"}


def _item(row: dict) -> dict:
    kind = next((t for t, a in ITEM_TYPES.items() if a == row["action"]), ADD)
    out = {"@type": kind, "@baseType": "DCSProductOrderItem", "id": row["item_id"], "state": row["state"]}
    if row.get("state_reason"):
        out["stateReason"] = row["state_reason"]
    if row["action"] == "add":
        out["productOffering"] = _offering(row.get("product_id") or "", row.get("product_name"))
        out["productAction"] = {"@type": "ApiProductActionAdd", **({"purpose": row["purpose"]} if row.get("purpose") else {}),
                                "targetApplication": {"@type": "ApplicationRef", "id": row.get("application_id") or "",
                                                      "@referredType": "Application"}}
        out["approvedProductOfferingTermOrCondition"] = [
            {"@type": "ProductOfferingTermOrCondition",
             "productOfferingTermOrConditionSpecRef": {"@type": "ProductOfferingTermOrConditionSpecRef", "id": t["spec_ref"]},
             **({"applicationLegalBasisForInputData": t["legal_basis"]} if t.get("legal_basis") else {}),
             **({"productOfferingTermOrConditionApproval": {"approvalDate": t["approved_at"]}} if t.get("approved_at") else {})}
            for t in row.get("terms") or []]
    if row.get("grant_id"):
        out["product"] = {"@type": "ProductRef", "id": row["grant_id"], "href": href("apiProduct", row["grant_id"])}
    return out


def as_order(order: dict, state: str | None = None) -> dict:
    """The recorded order as an ApiProductOrder_RES; `state` overrides the order's (the 201 answers `acknowledged`)."""
    out = {"@type": "ApiProductOrder", "id": order["order_id"], "href": href("apiProductOrder", order["order_id"]),
           "state": state or order["state"], "creationDate": iso(order["received_at"]),
           "channelPartner": {"@type": "PartyRoleRef", "id": order["partner_id"], "@referredType": "ChannelPartner"},
           "productOrderItem": [_item(i) for i in order["items"]]}
    if state is None and order.get("completed_at"):
        out["completionDate"] = iso(order["completed_at"])
    if order.get("external_id"):
        out["externalId"] = [{"@type": "ExternalIdentifier", "id": order["external_id"], "owner": "ChannelPartner",
                              "externalIdentifierType": "ApplicationOwnerCustomerOrder"}]
    if order.get("description"):
        out["description"] = order["description"]
    return out


def orders(db, partner_id: str | None) -> list[dict]:
    partner = partner_of(db, partner_id)
    rows = db["partner_orders"].find({"partner_id": partner["buyer_id"]}, {"_id": 0})
    return [as_order(o) for o in sorted(rows, key=lambda o: o["received_at"], reverse=True)]


def order(db, partner_id: str | None, order_id: str) -> dict:
    partner = partner_of(db, partner_id)
    found = db["partner_orders"].find_one({"order_id": order_id, "partner_id": partner["buyer_id"]}, {"_id": 0})
    if found is None:
        raise TmfError(404, f"No order {order_id} from {partner['name']}.")
    return as_order(found)


def _major(base: str | None) -> int:
    version = (base or "").rstrip("/").rsplit("/v", 1)[-1]
    try:
        return int(version.split(".")[0])
    except ValueError:
        return 0


def as_api_product(grant: dict, product: dict | None, partner: dict, app: dict | None, item_id: str = "1") -> dict:
    """A grant an order made, as the partner's ApiProduct (TMF637 inventory): active while the grant is."""
    from services.answer.contract import api_root, subscriptions_root

    order_id = grant["origin"].split(":", 1)[1]
    root = (api_root(product) or subscriptions_root(product)) if product else None
    name = (product or {}).get("name") or grant["product_id"]
    out = {"@type": "ApiProduct", "id": grant["grant_id"], "href": href("apiProduct", grant["grant_id"]), "name": name,
           "description": f"{name} for {(app or {}).get('name', grant['application_id'])}, in {grant['environment']}",
           "status": "active" if grant.get("status") == "active" else "suspended",
           "productOffering": _offering(grant["product_id"], (product or {}).get("name")),
           "productOrderItem": [{"@type": "RelatedOrderItem", "orderId": order_id, "orderHref": href("apiProductOrder", order_id),
                                 "orderItemId": item_id, "orderItemAction": "add"}],
           "purpose": grant["purpose"], "startDate": iso(grant["valid_from"]),
           "channelPartner": {"@type": "PartyRoleRef", "id": partner["buyer_id"], "name": partner["name"],
                              "@referredType": "ChannelPartner"}}
    if product and product.get("camara_api"):
        out["apiName"] = product["camara_api"]
    if root:
        out["apiVersionDetails"] = [{"@type": "ApiVersionDetails", "apiMajorVersion": _major(root), "basePath": root}]
    return out


def inventory(db, partner_id: str | None, grant_id: str | None = None) -> list[dict]:
    """What the partner holds through its orders: the grants an order made, for its applications."""
    partner = partner_of(db, partner_id)
    flt = {"partner_id": partner["buyer_id"], **({"grant_id": grant_id} if grant_id else {})}
    rows = sorted((g for g in db["grants"].find(flt, {"_id": 0}) if str(g.get("origin", "")).startswith("tmf931:")),
                  key=lambda g: (g["valid_from"], g["grant_id"]))
    items = {i["grant_id"]: i["item_id"] for o in db["partner_orders"].find({"partner_id": partner["buyer_id"]}, {"_id": 0})
             for i in o["items"] if i.get("grant_id")}
    pids = list({g["product_id"] for g in rows})
    products = {p["product_id"]: p for p in db["products"].find({"product_id": {"$in": pids}}, {"_id": 0})}
    apps = {a["buyer_id"]: a for a in db["buyers"].find({"kind": "application"}, {"_id": 0})}
    return [as_api_product(g, products.get(g["product_id"]), partner, apps.get(g["application_id"]), items.get(g["grant_id"], "1"))
            for g in rows]
