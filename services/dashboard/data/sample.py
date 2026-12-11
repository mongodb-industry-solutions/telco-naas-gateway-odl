"""The sample request and response of an application page's selected product.

The page's Request and Response panels are permanent: before a run they show the shapes the selected product's own
operation sends and returns. Nothing here is typed by hand:

- the operation, its path and its request body come from the product's API adapter, as the Product call builds them
  (`services/dashboard/product_call.py`), for the narrative's subscriber;
- the response is the studio's contract preview (`studio.preview`): the imported CAMARA definition's example, with the
  product's declared extension fields marked. A subscription's is the event the emission service sends instead (`push_event`):
  the CloudEvent in the shape `services/emission/emitter.py` builds, `data` holding the subscriptionId and what the product
  adds, so the sample matches what a run delivers.

Read-only: this module builds a description; the call itself is made by the routes, under their own guards.
"""

from __future__ import annotations

import json

from datetime import datetime, timezone

from services.answer import contract
from services.answer.adapters.values import standard_push_values
from services.answer.adapters import adapter_for, request_body
from services.dashboard.data import studio
from sim.fiber_locations import SCRIPT as FIBER_SCRIPT
from sim.identity import NARRATIVE_SUBSCRIBER, msisdn

AUTHORIZATION = "Bearer <the caller's access grant>"  # a placeholder: the console shows a grant's name, never its value (product_call.py)


EXAMPLE_TIME = "2026-10-26T09:00:00.000Z"  # an example, labelled as one by "sample" on the panel


def push_event(product: dict) -> dict:
    """The event a delivery of this subscription product carries, with example values: the emission service's CloudEvent
    (id, source, type, specversion, datacontenttype, time, data). `data` is the subscriptionId, then the standard answer's field
    (a standard subscription) or the declared extension fields the product's allow-list lets leave (an extension one)."""
    fields = set(product.get("fields", []))
    data = {"subscriptionId": "ssub-example", "phoneNumber": msisdn(NARRATIVE_SUBSCRIBER)}
    if product.get("contract_mode") == "extension":
        for e in product.get("extension_fields", []):
            if e.get("field_id") and e["field_id"] not in fields:
                continue  # an extension leaves only with its field
            data[e["name"]] = studio.EXTENSION_EXAMPLES.get(e["name"], "string")
    else:
        data.update(standard_push_values(product, {}, "sim_changes", datetime.now(timezone.utc)))
    event_type = ((product.get("event_types") or [{}])[0]).get("type") or product.get("event_type")
    return {"id": "dlv-example", "source": contract.subscriptions_root(product) or f"/p/{product['product_id']}", "type": event_type,
            "specversion": "1.0", "datacontenttype": "application/json", "time": EXAMPLE_TIME, "data": data}


def sample(product: dict, registry: dict | None, environment: str) -> dict | None:
    """{"operation", "request": {method, path, headers, body} | None, "response": {lines, raw} | None, "note"} for the
    product's first operation, or None when the product has no contract to show."""
    cdoc = studio.contract(product, registry)
    root = contract.api_root(product)
    ops = contract.operations(product, registry) if root else []
    op_id = ops[0]["id"] if ops else None
    # the operation the request names (the answer service's id is the path's last segment), so the response matches it
    match = next((o for o in (cdoc or {}).get("operations", []) if op_id and o["path"].strip("/").split("/")[-1] == op_id), None)
    shown = studio.preview(product, cdoc, match["operation_id"] if match else None)
    if shown is None:
        return None
    op = shown["operation"]
    headers = {"Authorization": AUTHORIZATION, "X-Environment": environment}
    if product.get("kind") == "request" and root and op_id:
        adapter = adapter_for(product)
        if adapter is not None and adapter.identifier == "location":
            first = FIBER_SCRIPT[0]
            body = {"location": {"lat": first.lat, "lng": first.lng}}
        else:
            body = request_body(adapter, msisdn(NARRATIVE_SUBSCRIBER))
        request = {"method": "POST", "path": f"{root}/{op_id}", "headers": headers, "body": body}
        note = None
    elif op["method"] == "CALLBACK":
        request, note = None, "A source event starts this delivery: the operator sends it to the application's callback, so the application sends no request."
    else:
        request = {"method": op["method"], "path": f"{root or ''}{op['path']}", "headers": headers, "body": None}
        note = "The body is built when the call is made."
    response = {"lines": shown["lines"], "raw": shown["raw"]}
    if op["method"] == "CALLBACK":  # a subscription's response is the event it delivers, as the emission service builds it
        event = push_event(product)
        response = {"lines": studio.json_lines(event, set()), "raw": json.dumps(event, indent=2)}
    return {"operation": {k: op.get(k) for k in ("method", "path", "operation_id", "summary")}, "request": request,
            "response": response, "note": note}
