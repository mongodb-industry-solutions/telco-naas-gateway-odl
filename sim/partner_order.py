"""The simulated channel partner's order: Lattice orders a live product for one of its applications, through
the operator's TMF931 door (contracts/tmf931/v5.2.1; the desk serves it, services/desk/tmf931.py).

Usage (from the repo root; the desk running, make desk or make dashboard):
  uv run python -m sim.partner_order --product sim-swap-standard --application app-cedar-fraud
  uv run python -m sim.partner_order --list            # Lattice's inventory: what its orders hold

The order is an ApiProductOrder with one ApiProductOrderItemAdd, shaped as the spec's own example: the product
offering (the product's id in the operator's catalog), the target application, the purpose, and the terms the
application owner approved, with the legal basis it declares for its input data. The partner names itself in
X-Channel-Partner, the demo's stand-in for the client the operator's ingress would authenticate. The order's state
change comes back to Lattice's listener, the simulated partner sink (make sink), at /tmf931/listener/….

The console's lever ("Lattice orders … for Cedar", on the application's workspace) sends the same body, built here.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
import uuid

PARTNER = "partner-lattice"
PARTNER_NAME = "Lattice Exchange"
DESK_DEFAULT = "http://127.0.0.1:8900"
BASE = "/tmf-api/openGatewayOperateAPIOnboardingAndOrdering/v5"
PURPOSE = "dpv:FraudPreventionAndDetection"  # Lattice's applications screen for fraud (Meridian, Cedar)
LEGAL_BASIS = "dpv:LegitimateInterest"


def order_body(product_id: str, application_id: str, purpose: str = PURPOSE, reference: str | None = None,
               approved_at: str = "2026-10-30T00:00:00.000Z") -> dict:
    """One ApiProductOrder_FVO: add `product_id` for `application_id`, with the application owner's approved terms."""
    reference = reference or f"LX-{uuid.uuid4().hex[:8].upper()}"
    return {
        "@type": "ApiProductOrder",
        "description": f"{PARTNER_NAME} orders {product_id} for {application_id}",
        "externalId": [{"@type": "ExternalIdentifier", "id": reference, "owner": "ChannelPartner",
                        "externalIdentifierType": "ApplicationOwnerCustomerOrder"}],
        "productOrderItem": [{
            "@type": "ApiProductOrderItemAdd", "@baseType": "DCSProductOrderItem", "id": "1",
            "productOffering": {"@type": "ProductOfferingRef", "id": product_id, "@referredType": "OpenGatewayProductOffering"},
            "productAction": {"@type": "ApiProductActionAdd", "purpose": purpose,
                              "targetApplication": {"@type": "ApplicationRef", "id": application_id, "@referredType": "Application"}},
            "approvedProductOfferingTermOrCondition": [{
                "@type": "ProductOfferingTermOrCondition",
                "productOfferingTermOrConditionSpecRef": {"@type": "ProductOfferingTermOrConditionSpecRef", "id": f"{product_id}-terms",
                                                          "@referredType": "OpenGatewayProductOfferingTermOrConditionSpecification"},
                "productOfferingTermOrConditionApproval": {"approvalDate": approved_at},
                "applicationLegalBasisForInputData": LEGAL_BASIS}],
        }],
    }


def send(desk: str, method: str, path: str, body: dict | None = None, actor: str | None = None,
         timeout_s: float = 15.0) -> tuple[int, object]:
    headers = {"Content-Type": "application/json", "X-Channel-Partner": PARTNER, **({"X-Actor": actor} if actor else {})}
    req = urllib.request.Request(desk.rstrip("/") + BASE + path, data=json.dumps(body).encode() if body is not None else None,
                                 method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"null")
        except ValueError:
            return e.code, None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sim.partner_order", description=__doc__.splitlines()[0])
    parser.add_argument("--desk", default=DESK_DEFAULT)
    parser.add_argument("--product", help="the product offering to order (a live product's id)")
    parser.add_argument("--application", default="app-cedar-fraud", help="one of Lattice's applications")
    parser.add_argument("--purpose", default=PURPOSE)
    parser.add_argument("--list", action="store_true", help="Lattice's inventory instead of an order")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    if args.list:
        status, out = send(args.desk, "GET", "/apiProduct")
    elif args.product:
        status, out = send(args.desk, "POST", "/apiProductOrder", order_body(args.product, args.application, args.purpose),
                           actor=f"{PARTNER_NAME} (simulated partner, sim.partner_order)")
    else:
        parser.error("--product or --list")
    print(f"HTTP {status}")
    print(json.dumps(out, indent=2))
    return 0 if 200 <= status < 300 else 1


if __name__ == "__main__":
    sys.exit(main())
