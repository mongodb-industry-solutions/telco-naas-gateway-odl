"""Operator-defined products: exactly the selected registry fields, each in a form its registry entry
allows, through one generic endpoint, `POST /p/{product_id}/facts/v0/retrieve` with `{phoneNumber}` (and `maxAge` when a
time field leaves as a boolean). Labelled honestly on the wire and in the Studio: not a CAMARA API.

There is no imported definition to read, so the contract is generated from the product: the same document the Studio
shows on its Contract page, and the one the answer service validates requests and answers against. The
name a field takes on the wire is the registry's (`field_registry.wire_names`), decided once, never per product.

What each form answers (`project`):
- `raw`: a windowed family's latest entry (its time, or the attribute named); a current-state family's value; an
  as-of. null when the record holds none.
- `boolean`: a time field, "a change within maxAge hours"; any other, its current value (null when not reported).
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta

from services.answer.adapters.values import entries, field_value, utc, wire

API_BASE = "/facts/v0"
OPERATION = "/retrieve"
MAX_AGE = {"minimum": 1, "maximum": 2400, "default": 240}  # hours, as SIM Swap's and Device Swap's windows
EXAMPLES = {"sim_changes.channel": "retail", "legal_basis.status": "granted", "legal_basis.basis": "legitimate_interest"}
DATE_EXAMPLE = "2026-10-26T09:00:00.000Z"


def wire_name(field: dict, form: str) -> str:
    """The registry's wire name for this form, else a camelCase of the field id."""
    named = (field.get("wire_names") or {}).get(form)
    if named:
        return named
    parts = re.split(r"[._]", field["field_id"])
    return parts[0] + "".join(p[:1].upper() + p[1:] for p in parts[1:])


def is_time(field: dict) -> bool:
    return field.get("data_type") == "date"


def field_schema(field: dict, form: str) -> dict:
    if form == "boolean" and is_time(field):
        return {"type": "boolean", "description": f"{field['description']} (within maxAge hours)", "example": True}
    if form == "boolean" or field.get("data_type") == "boolean":  # a current state: null when never reported
        return {"type": "boolean", "nullable": True, "description": f"{field['description']} (currently)", "example": True}
    if is_time(field):
        return {"type": "string", "format": "date-time", "nullable": True, "description": field["description"], "example": DATE_EXAMPLE}
    return {"type": "string", "nullable": True, "description": field["description"], "example": EXAMPLES.get(field["field_id"], "string")}


def response_properties(product: dict, registry: dict[str, dict]) -> dict:
    forms = product.get("field_forms") or {}
    props = {}
    for fid in product.get("fields", []):
        f = registry.get(fid)
        if f is None or fid not in forms:
            continue
        props[wire_name(f, forms[fid])] = field_schema(f, forms[fid])
    return props


EXTENSION_SCHEMAS = {
    "receiptRef": {"type": "string", "description": "The receipt that records this answer (operator extension).", "example": "rcpt-0001"},
    "dataStatus": {"type": "string", "enum": ["CURRENT", "STALE"], "description": "CURRENT, or STALE beyond the freshness objective (operator extension).", "example": "CURRENT"},
    "watermarkAgeMs": {"type": "integer", "description": "Only when dataStatus is STALE: how far behind the facts are (operator extension).", "example": 30000},
}


def needs_max_age(product: dict, registry: dict[str, dict]) -> bool:
    forms = product.get("field_forms") or {}
    return any(forms.get(fid) == "boolean" and is_time(registry.get(fid) or {}) for fid in product.get("fields", []))


def openapi(product: dict, registry: dict[str, dict]) -> dict:
    """The generated OpenAPI 3.0.3 document for one operator-defined product."""
    props = response_properties(product, registry)
    for e in product.get("extension_fields", []):
        props[e["name"]] = EXTENSION_SCHEMAS.get(e["name"], {"type": "string"})
    request = {"type": "object", "additionalProperties": False, "required": ["phoneNumber"],
               "properties": {"phoneNumber": {"$ref": "#/components/schemas/PhoneNumber"}}}
    if needs_max_age(product, registry):
        request["properties"]["maxAge"] = {"type": "integer", **MAX_AGE, "description": "Hours to look back for a boolean time field."}
    error = {"type": "object", "required": ["status", "code", "message"],
             "properties": {"status": {"type": "integer"}, "code": {"type": "string"}, "message": {"type": "string"}}}
    responses = {"200": {"description": "The selected facts.", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Facts"}}}}}
    for status, codes in ((400, ["INVALID_ARGUMENT"] + (["OUT_OF_RANGE"] if "maxAge" in request["properties"] else [])),
                          (401, ["UNAUTHENTICATED"]), (403, ["PERMISSION_DENIED"]), (404, ["IDENTIFIER_NOT_FOUND"]),
                          (422, ["MISSING_IDENTIFIER"]), (429, ["QUOTA_EXCEEDED", "TOO_MANY_REQUESTS"])):
        responses[str(status)] = {"description": ", ".join(codes), "content": {"application/json": {"schema": {
            "allOf": [{"$ref": "#/components/schemas/ErrorInfo"},
                      {"type": "object", "properties": {"status": {"enum": [status]}, "code": {"enum": codes}}}]}}}}
    return {
        "openapi": "3.0.3",
        "info": {"title": f"{product['name']} (operator-defined)", "version": "0.1.0",
                 "description": "Operator-defined: not a CAMARA API. Generated by the gateway from the product's selected registry "
                                "fields; each field leaves only in a form its registry entry allows."},
        "servers": [{"url": "{apiRoot}" + API_BASE, "variables": {"apiRoot": {"default": f"/p/{product['product_id']}"}}}],
        "paths": {OPERATION: {"post": {"operationId": "retrieveFacts", "summary": "Retrieve the selected facts for a phone number",
                                       "description": "Returns exactly the product's allow-listed fields, each in its declared form.",
                                       "requestBody": {"required": True, "content": {"application/json": {"schema": {"$ref": "#/components/schemas/FactsRequest"}}}},
                                       "responses": responses}}},
        "components": {"schemas": {
            "PhoneNumber": {"type": "string", "pattern": r"^\+[1-9][0-9]{4,14}$", "example": "+447700900000"},
            "FactsRequest": request,
            "Facts": {"type": "object", "additionalProperties": False, "properties": props},
            "ErrorInfo": error}},
    }


def project(product: dict, registry: dict[str, dict], record: dict, max_age_h: int | None, now: datetime) -> dict:
    """Exactly the selected fields, each in its declared form, under its registry wire name. Nothing else."""
    forms = product.get("field_forms") or {}
    body = {}
    for fid in product.get("fields", []):
        f, form = registry.get(fid), forms.get(fid)
        if f is None or form is None:
            continue
        if form == "boolean" and is_time(f):
            family = fid.partition(".")[0]
            hours = max_age_h if max_age_h is not None else MAX_AGE["default"]
            value = any(utc(e["ts"]) >= now - timedelta(hours=hours) for e in entries(record, family))
        else:
            value = wire(field_value(record, fid, None, product.get("purpose")))
            if form == "boolean" and value is not None:
                value = bool(value)
        body[wire_name(f, form)] = value
    return body
