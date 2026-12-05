"""The partner's usage: TMF635 Product Usage Management v5.0.0 (contracts/tmf635/v5.0.0/SOURCE.md).

A channel partner (Lattice) reads the rated usage of the applications it brings, as the operator settles it: one
`ProductUsage` per usage rollup (day × environment × application × product × grant) on the
customer line with rated calls. The same figures as the Settlement page's partner rows, so the export, the page and
the receipts agree (a live check reconciles all three).

- **`GET /productUsage`**: the partner's usage, newest day first. TMF630 attribute filters on the day
  (`usageDate`, `usageDate.gte`, `usageDate.lte`), `offset` and `limit`; `X-Total-Count` and `X-Result-Count`.
- **`GET /productUsage/{id}`**: one usage record. Its id is stable: derived from the rollup's key.
- Each record: `status: rated`; `usageType: apiCall`; the day, application, environment, calls, rated calls and the
  rollup's cut-off as characteristics (`dayComplete` false while the day is still open); the rated amount as a
  `usageProductPrice`, with the partner's configured share beside it; the organisation and the partner as related
  parties; the product as the specification and the grant as the product (linked to TMF931's inventory when an order
  made it).

Read-only: the operator records usage; a partner reads it. Creating, patching and deleting usage, export jobs and
the hub aren't served. The partner names itself in `X-Channel-Partner`, as for TMF931.
"""

from __future__ import annotations

import hashlib
from datetime import date, datetime
from decimal import Decimal

from services.desk import tmf931, tmfspec
from services.desk.tmf931 import TmfError, partner_of
from services.metering.rollups import COLLECTION
from sim.envelope import utc_iso
from sim.kafka import REPO_ROOT

SPEC_PATH = REPO_ROOT / "contracts" / "tmf635" / "v5.0.0" / "TMF635-Product_Usage_Management-v5.0.0.oas.yaml"
BASE = "/tmf-api/productUsageManagement/v5"  # the spec's servers[0]: {apiRoot}/tmf-api/productUsageManagement/v5/
USAGE = f"{BASE}/productUsage"
FILTERS = ("usageDate", "usageDate.gte", "usageDate.lte")


def problems(instance, name: str) -> list[str]:
    """Where `instance` breaks TMF635's schema `name` (with its discriminators); [] if valid."""
    return tmfspec.problems(SPEC_PATH, instance, name)


def usage_id(rollup_id: str) -> str:
    return "pu-" + hashlib.sha256(rollup_id.encode()).hexdigest()[:24]


def _chars(r: dict) -> list[dict]:
    def s(name, value, value_type=None):
        return {"@type": "StringCharacteristic", "name": name, "value": value, **({"valueType": value_type} if value_type else {})}

    def i(name, value):
        return {"@type": "IntegerCharacteristic", "name": name, "value": value}

    return [s("usageDate", r["day"], "date"), s("application", r["application_id"]), s("environment", r["environment"]),
            i("calls", r["calls"]), i("ratedCalls", r["rated"]["quantity"]), i("refusedCalls", r["refused"]),
            s("countedTo", utc_iso(r["rolled_up_as_of"]), "date-time"),
            {"@type": "BooleanCharacteristic", "name": "dayComplete", "value": bool(r.get("complete"))}]


def _money(currency: str | None, value) -> dict:
    return {"unit": currency, "value": float(value)}


def as_usage(r: dict, partner: dict, product: dict | None, grant: dict | None, org: dict | None) -> dict:
    """One rollup with rated calls, as the partner's ProductUsage_RES."""
    rid = usage_id(r["_id"])
    rated = r["rated"]
    share = (partner.get("settlement") or {}).get("share")
    prices = [{"@type": "ProductPrice", "name": "Rated calls", "priceType": "usage", "unitOfMeasure": "call",
               "description": f"{rated['quantity']} rated calls of {(product or {}).get('name') or r['product_id']}",
               "price": {"@type": "Price", "dutyFreeAmount": _money(rated["currency"], rated["amount"])}}]
    if share is not None:
        part = Decimal(repr(rated["amount"])) * Decimal(repr(share))
        prices.append({"@type": "ProductPrice", "name": "Channel partner's share", "priceType": "usage",
                       "description": f"{share:.0%} of the rated amount: a parameter configured for the demo",
                       "price": {"@type": "Price", "percentage": share * 100,
                                 "dutyFreeAmount": _money(rated["currency"], round(part, 6))}})
    from_order = grant is not None and str(grant.get("origin", "")).startswith("tmf931:")
    out = {"@type": "ProductUsage", "id": rid, "href": f"{USAGE}/{rid}", "creationDate": utc_iso(r["first_ts"]),
           "lastUpdate": utc_iso(r["rolled_up_at"]), "status": "rated", "usageType": "apiCall",
           "usageCharacteristic": _chars(r), "usageProductPrice": prices,
           "usageSpecification": {"@type": "ProductUsageSpecificationRef", "@referredType": "ProductUsageSpecification",
                                  "id": r["product_id"], "name": (product or {}).get("name") or r["product_id"]},
           "relatedParty": [
               {"@type": "RelatedPartyRefOrPartyRoleRef", "role": "channelPartner",
                "partyOrPartyRole": {"@type": "PartyRoleRef", "@referredType": "ChannelPartner", "id": partner["buyer_id"],
                                     "name": partner["name"]}},
               {"@type": "RelatedPartyRefOrPartyRoleRef", "role": "customer",
                "partyOrPartyRole": {"@type": "PartyRef", "@referredType": "Organization", "id": r["organisation_id"],
                                     "name": (org or {}).get("name") or r["organisation_id"]}}]}
    if r.get("grant_id"):
        out["product"] = {"@type": "ProductRef", "@referredType": "ApiProduct", "id": r["grant_id"],
                          **({"href": tmf931.href("apiProduct", r["grant_id"])} if from_order else {})}
    return out


def _day_filter(params: dict) -> dict:
    flt = {}
    for key in FILTERS:
        value = params.get(key)
        if value is None:
            continue
        try:
            date.fromisoformat(value)
        except ValueError:
            raise TmfError(400, f"{key} must be a date (YYYY-MM-DD), not {value!r}.") from None
        op = {"usageDate": "$eq", "usageDate.gte": "$gte", "usageDate.lte": "$lte"}[key]
        flt[op] = value
    return {"day": flt} if flt else {}


def _paging(params: dict) -> tuple[int, int | None]:
    try:
        offset = int(params.get("offset") or 0)
        limit = int(params["limit"]) if params.get("limit") not in (None, "") else None
    except ValueError:
        raise TmfError(400, "offset and limit are integers.") from None
    if offset < 0 or (limit is not None and limit < 0):
        raise TmfError(400, "offset and limit can't be negative.")
    return offset, limit


def _rows(db, partner: dict, extra: dict) -> list[dict]:
    flt = {"partner_id": partner["buyer_id"], "line": "customer", "rated": {"$ne": None}, **extra}
    return sorted(db[COLLECTION].find(flt), key=lambda r: (r["day"], r["_id"]), reverse=True)


def _render(db, partner: dict, rows: list[dict]) -> list[dict]:
    pids = list({r["product_id"] for r in rows})
    products = {p["product_id"]: p for p in db["products"].find({"product_id": {"$in": pids}}, {"_id": 0})}
    gids = list({r["grant_id"] for r in rows if r.get("grant_id")})
    grants = {g["grant_id"]: g for g in db["grants"].find({"grant_id": {"$in": gids}}, {"_id": 0})}
    orgs = {b["buyer_id"]: b for b in db["buyers"].find({"kind": "organisation"}, {"_id": 0})}
    return [as_usage(r, partner, products.get(r["product_id"]), grants.get(r.get("grant_id")), orgs.get(r["organisation_id"]))
            for r in rows]


def usage(db, partner_id: str | None, params: dict) -> tuple[list[dict], int]:
    """The partner's ProductUsage, newest day first, and the total before paging (X-Total-Count)."""
    partner = partner_of(db, partner_id)
    rows = _rows(db, partner, _day_filter(params))
    offset, limit = _paging(params)
    page = rows[offset:offset + limit if limit is not None else None]
    return _render(db, partner, page), len(rows)


def one(db, partner_id: str | None, ident: str) -> dict:
    partner = partner_of(db, partner_id)
    for r in _rows(db, partner, {}):
        if usage_id(r["_id"]) == ident:
            return _render(db, partner, [r])[0]
    raise TmfError(404, f"No ProductUsage {ident} for this partner.")
