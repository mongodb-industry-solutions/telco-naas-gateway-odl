"""Product studio (`/studio/…`): what the Studio's pages read. Writes nothing.

The Studio's writes go to the desk (services/desk) through services/dashboard/desk.py; this module only reads. The
pages: the catalog of product lines, the registry (Stage 0: what we have, who reads it, whether it flows),
the compose page's adapters, and one line's six steps with its state rail.

The contract preview is rendered from the imported CAMARA definitions (`contracts/camara/<api>/<pin>/`), never typed:
a product whose pin is not imported says so. An operator-defined product's contract is generated from its fields
(services/answer/adapters/operator_defined.py). The preview follows the fields selected on Sources: a premium tier
shows exactly the extension fields it declares, an operator-defined one exactly its selected fields.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import yaml

from services.answer.adapters import ADAPTERS, adapter_for, api_of, generated_contract, operator_defined
from services.answer.contract import api_root, operations  # read-only: where and how the answer service serves a product
from services.governance.entitlement import OPEN, STUDIO_APP
from services.dashboard import data
from services.dashboard.data.portfolio import LIFECYCLE, PRODUCT_ORDER, PURPOSES, ordered, provenance, watermark
from sim.kafka import REPO_ROOT

CONTRACTS = REPO_ROOT / "contracts" / "camara"
# camara_api -> (directory under contracts/camara, definition file)
CONTRACT_FILES = {
    "sim-swap": ("sim-swap", "sim-swap.yaml"),
    "sim-swap-subscriptions": ("sim-swap", "sim-swap-subscriptions.yaml"),
    "device-swap": ("device-swap", "device-swap.yaml"),
    "device-roaming-status": ("device-roaming-status", "device-roaming-status.yaml"),
    "consent-info": ("consent-info", "consent-info.yaml"),
    "call-forwarding-signal": ("call-forwarding-signal", "call-forwarding-signal.yaml"),
    "quality-on-demand": ("quality-on-demand", "quality-on-demand.yaml"),
    "qos-profiles": ("quality-on-demand", "qos-profiles.yaml"),  # one repository, one pin: r3.2 holds both definitions
}
# OpenAPI operation keys (HTTP verbs read from the spec), one string so the dashboard's static
# no-write check (a test) stays strict about database command names.
METHODS = "get post put patch delete".split()


@lru_cache(maxsize=16)
def load_spec(path: str) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def _resolve(spec: dict, schema: dict | None, depth: int = 0) -> dict:
    """Follow local $refs and merge allOf, enough to list a schema's top-level fields."""
    if not schema or depth > 6:
        return {}
    if "$ref" in schema:
        name = schema["$ref"].split("/")[-1]
        return _resolve(spec, spec.get("components", {}).get("schemas", {}).get(name), depth + 1)
    if "allOf" in schema:
        merged = {"properties": {}, "required": []}
        for part in schema["allOf"]:
            r = _resolve(spec, part, depth + 1)
            merged["properties"].update(r.get("properties", {}))
            merged["required"] += r.get("required", [])
        return merged
    return schema


def schema_fields(spec: dict, schema: dict | None) -> list[dict]:
    resolved = _resolve(spec, schema)
    required = set(resolved.get("required", []))
    fields = []
    for name, prop in (resolved.get("properties") or {}).items():
        p = _resolve(spec, prop) if "$ref" in prop or "allOf" in prop else prop
        fields.append({"name": name, "type": p.get("type", "object"), "format": p.get("format"), "required": name in required,
                       "example": p.get("example"), "description": " ".join(str(p.get("description", "")).split())[:160]})
    return fields


PLACEHOLDERS = {"date-time": "2026-10-26T09:00:00.000Z", "uri-reference": "https://operator.example/notifications"}


# Identity rule even in examples: the synthetic narrative number, never the spec's sample number.
NAME_EXAMPLES = {"phoneNumber": "+447700900000", "countryCode": 262, "countryName": ["DE"]}  # roaming: the spec's own example country


def example_value(spec: dict, schema: dict | None, depth: int = 0, name: str | None = None):
    """An example instance of a schema: the spec's own `example` where it gives one, else a typed placeholder."""
    schema = _resolve(spec, schema) if schema and ("$ref" in schema or "allOf" in schema) else (schema or {})
    if name in NAME_EXAMPLES:
        return NAME_EXAMPLES[name]
    if "example" in schema:
        return schema["example"]
    if schema.get("enum"):
        return schema["enum"][0]
    kind = schema.get("type", "object" if schema.get("properties") else None)
    if kind == "object" or schema.get("properties"):
        if depth > 3:
            return {}
        return {key: example_value(spec, prop, depth + 1, key) for key, prop in (schema.get("properties") or {}).items()}
    if kind == "array":
        return [example_value(spec, schema.get("items"), depth + 1)] if depth <= 3 else []
    if kind == "boolean":
        return True
    if kind in ("integer", "number"):
        return 0
    if kind == "string":
        return PLACEHOLDERS.get(schema.get("format"), "string")
    return None


def contract(product: dict, registry: dict[str, dict] | None = None) -> dict:
    """The imported CAMARA operations and fields for this product's pin, or why there are none. An operator-defined
    product's contract is generated from its fields when the registry is given."""
    api, pin = api_of(product), product.get("api_version")
    adapter = adapter_for(product)
    if adapter is not None and adapter.contract_root != "camara" and adapter.contract:  # authored here
        directory, _, filename = adapter.contract
        path = REPO_ROOT / "contracts" / adapter.contract_root / directory / pin / filename
        spec = load_spec(str(path))
        info = spec.get("info") or {}
        return {"available": True, "authored": True, "title": info.get("title"), "version": info.get("version"), "pin": pin,
                "source": str(path.relative_to(REPO_ROOT)).replace("\\", "/"), "operations": _operations(spec, product)}
    if api is None:
        if registry is None:
            return {"available": False, "reason": "operator-defined product: no CAMARA contract"}
        spec = operator_defined.openapi(product, registry)
        info = spec["info"]
        return {"available": True, "generated": True, "title": info["title"], "version": info["version"], "pin": pin,
                "source": "generated from the product's fields", "operations": _operations(spec, product), "_spec": spec}
    directory, filename = CONTRACT_FILES.get(api, (api, f"{api}.yaml"))
    path = CONTRACTS / directory / pin / filename
    if not path.exists():
        return {"available": False, "reason": f"CAMARA {api} {pin}: definition not imported yet", "expected_path": str(path.relative_to(REPO_ROOT))}
    spec = load_spec(str(path))
    info = spec.get("info") or {}
    return {"available": True, "title": info.get("title"), "version": info.get("version"), "pin": pin,
            "source": str(path.relative_to(REPO_ROOT)).replace("\\", "/"), "operations": _operations(spec, product)}


def spec_of(contract_doc: dict) -> dict:
    return contract_doc.get("_spec") or load_spec(str(REPO_ROOT / contract_doc["source"]))


def public(contract_doc: dict | None) -> dict | None:
    """The contract as the API returns it: without the generated spec object."""
    return contract_doc and {k: v for k, v in contract_doc.items() if k != "_spec"}


def _operations(spec: dict, product: dict) -> list[dict]:
    operations = []
    for route, item in (spec.get("paths") or {}).items():
        for method in METHODS:
            op = item.get(method)
            if not op:
                continue
            body = (((op.get("requestBody") or {}).get("content") or {}).get("application/json") or {}).get("schema")
            ok = next((r for code, r in (op.get("responses") or {}).items() if str(code).startswith("2")), {}) or {}
            ok = _resolve(spec, ok) if "$ref" in ok else ok
            response = ((ok.get("content") or {}).get("application/json") or {}).get("schema")
            operations.append({"method": method.upper(), "path": route, "operation_id": op.get("operationId"),
                               "summary": op.get("summary"), "description": op.get("description"),
                               "request": schema_fields(spec, body), "response": schema_fields(spec, response),
                               "response_schema": response})
            # Callbacks (notifications the operator sends to the buyer): for event products, the payload that matters.
            for cb_name, cb in (op.get("callbacks") or {}).items():
                for _expr, cb_item in (cb or {}).items():
                    cb_op = (cb_item or {}).get("post") or {}
                    content = (cb_op.get("requestBody") or {}).get("content") or {}
                    cb_schema = next((c.get("schema") for c in content.values() if c.get("schema")), None)
                    # The CloudEvent picks its payload by a discriminator on `type`: follow the product's event type.
                    mapping = ((_resolve(spec, cb_schema) if cb_schema else {}).get("discriminator") or {}).get("mapping") or {}
                    if product.get("event_type") in mapping:
                        cb_schema = {"$ref": mapping[product["event_type"]]}
                    if cb_schema:
                        operations.append({"method": "CALLBACK", "path": cb_name, "operation_id": cb_op.get("operationId") or cb_name,
                                           "summary": cb_op.get("summary") or "Notification sent to the buyer's callback",
                                           "description": cb_op.get("description"),
                                           "request": [], "response": schema_fields(spec, cb_schema), "response_schema": cb_schema})
    return operations


EXTENSION_EXAMPLES = {"swapped": True, "latestSimChange": "2026-10-26T09:00:00.000Z", "channel": "retail", "asOf": "2026-10-26T09:00:00.000Z", "receiptRef": "rcpt-0001",
                      "dataStatus": "STALE", "watermarkAgeMs": 30000}  # the example shows both: watermarkAgeMs only when STALE


def preview(product: dict, contract_doc: dict | None, operation_id: str | None = None) -> dict | None:
    """The selected operation's response body as JSON lines, extension fields marked.

    Standard fields come from the imported spec; declared extension fields (contract_mode `extension`) are
    appended and marked as operator-defined. Values are examples, labelled as such.
    """
    if not contract_doc or not contract_doc.get("available") or not contract_doc["operations"]:
        return None
    ops = contract_doc["operations"]
    default = next((o for o in ops if o["method"] == "CALLBACK"), None) if product.get("kind") == "subscription" else None
    op = next((o for o in ops if o["operation_id"] == operation_id), None) or default or next((o for o in ops if o["response"]), ops[0])
    spec = spec_of(contract_doc)
    body = example_value(spec, op.get("response_schema"))
    if isinstance(body, list):  # an array response (Call Forwarding Signal's /call-forwardings): shown as the array
        return {"operation": {k: op[k] for k in ("method", "path", "operation_id", "summary")},
                "lines": json_lines(body, set()), "raw": json.dumps(body, indent=2), "extension_keys": [],
                "note": "An array response: it carries no extension fields." if product.get("extension_fields") else None}
    body = body if isinstance(body, dict) else ({} if body is None else {"value": body})
    for key in getattr(adapter_for(product), "response_omits", ()):  # optional properties the gateway never sends
        body.pop(key, None)
    extension = []
    if product.get("contract_mode") in ("extension", "operator-defined"):
        chosen = set(product.get("fields", []))
        for e in product.get("extension_fields", []):
            if e.get("field_id") and e["field_id"] not in chosen:
                continue  # an extension leaves only with its field (the Sources selection)
            if product.get("contract_mode") == "extension" and e["name"] in body:
                continue  # the operation's standard response already has it (swapped on check, latestSimChange on retrieve-date)
            body[e["name"]] = EXTENSION_EXAMPLES.get(e["name"], "string")
            extension.append(e["name"])
    return {"operation": {k: op[k] for k in ("method", "path", "operation_id", "summary")},
            "lines": json_lines(body, set(extension)), "raw": json.dumps(body, indent=2), "extension_keys": extension}


def json_lines(body: dict | list, extension: set[str]) -> list[dict]:
    """Pretty JSON as lines of tinted segments; a top-level extension key marks its whole block. A top-level array
    (a response that is one) is drawn as the array."""
    lines: list[dict] = []

    def emit(segments, kind, indent):
        lines.append({"indent": indent, "kind": kind, "segments": segments})

    def scalar(v):
        if isinstance(v, bool) or v is None:
            return {"t": json.dumps(v), "c": "lit"}
        if isinstance(v, (int, float)):
            return {"t": json.dumps(v), "c": "num"}
        return {"t": json.dumps(v), "c": "str"}

    def walk(key, v, indent, kind, last):
        comma = [] if last else [{"t": ",", "c": "punct"}]
        head = [{"t": json.dumps(key), "c": "key"}, {"t": ": ", "c": "punct"}] if key is not None else []
        if isinstance(v, (dict, list)) and v:
            items = list(v.items()) if isinstance(v, dict) else [(None, x) for x in v]
            emit(head + [{"t": "{" if isinstance(v, dict) else "[", "c": "punct"}], kind, indent)
            for i, (k, child) in enumerate(items):
                walk(k, child, indent + 1, kind, i == len(items) - 1)
            emit([{"t": "}" if isinstance(v, dict) else "]", "c": "punct"}] + comma, kind, indent)
        elif isinstance(v, (dict, list)):
            emit(head + [{"t": "{}" if isinstance(v, dict) else "[]", "c": "punct"}] + comma, kind, indent)
        else:
            emit(head + [scalar(v)] + comma, kind, indent)

    if isinstance(body, list):
        emit([{"t": "[", "c": "punct"}], "standard", 0)
        for i, v in enumerate(body):
            walk(None, v, 1, "standard", i == len(body) - 1)
        emit([{"t": "]", "c": "punct"}], "standard", 0)
        return lines
    emit([{"t": "{", "c": "punct"}], "standard", 0)
    items = list(body.items())
    for i, (k, v) in enumerate(items):
        walk(k, v, 1, "extension" if k in extension else "standard", i == len(items) - 1)
    emit([{"t": "}", "c": "punct"}], "standard", 0)
    return lines


def _pointer(spec: dict, ref: str) -> dict:
    """A local JSON pointer (#/components/responses/Generic400) into the spec."""
    node = spec
    for key in ref.lstrip("#/").split("/"):
        node = (node or {}).get(key, {})
    return node or {}


def declared_errors(spec: dict, route: str, method: str) -> list[dict]:
    """The error codes the imported spec declares for one operation, per HTTP status (read, never typed)."""
    op = ((spec.get("paths") or {}).get(route) or {}).get(method.lower()) or {}
    out = []
    for status, response in sorted((op.get("responses") or {}).items()):
        if not str(status).isdigit() or int(status) < 400:
            continue
        if "$ref" in response:
            response = _pointer(spec, response["$ref"])
        schema = ((response.get("content") or {}).get("application/json") or {}).get("schema") or {}
        merged = _resolve(spec, schema)  # follows $ref and merges allOf: the code's enum survives the merge
        out.append({"status": int(status), "codes": (merged.get("properties") or {}).get("code", {}).get("enum", [])})
    return out


def wire(product: dict, contract_doc: dict | None, preview_doc: dict | None) -> dict:
    """What an application meets on the wire: where the product is served, its declared extension fields, and every
    error code it may return: the CAMARA operation's, per status, plus the product's own declared extension_errors."""
    root = api_root(product)
    errors = []
    op = (preview_doc or {}).get("operation") or {}
    if contract_doc and contract_doc.get("available") and op.get("method") not in (None, "CALLBACK"):
        spec = spec_of(contract_doc)
        origin = "generated" if contract_doc.get("generated") else "CAMARA"  # operator-defined: not a CAMARA spec
        errors = [{**e, "source": origin} for e in declared_errors(spec, op["path"], op["method"])]
    errors += [{"status": e["status"], "codes": [e["code"]], "source": "product", "meaning": e.get("meaning"),
                "since_release": e.get("since_release")} for e in product.get("extension_errors", [])]
    return {"api_root": root, "served": bool(root), "extension_fields": product.get("extension_fields", []),
            "errors": sorted(errors, key=lambda e: (e["status"], e["source"] != "CAMARA")),
            "generic_5xx": "Commonalities' generic 5xx (e.g. 503 UNAVAILABLE) are undocumented by default and may occur on any API."}


def field_detail(db, field_id: str) -> dict | None:
    return db["field_registry"].find_one({"field_id": field_id}, {"_id": 0})


def studio(db, product_id: str | None = None, operation_id: str | None = None) -> dict:
    products = ordered(list(db["products"].find({}, {"_id": 0})), "product_id", PRODUCT_ORDER)
    selected = next((p for p in products if p["product_id"] == product_id), products[0] if products else None)
    registry = list(db["field_registry"].find({}, {"_id": 0}).sort("field_id", 1))
    deps = {d["dependency_id"]: d for d in db["source_dependencies"].find({}, {"_id": 0})}
    chosen = set(selected.get("fields", [])) if selected else set()
    sources = []
    for dep_id in sorted({f["source_dependency_id"] for f in registry}):
        sources.append({
            "dependency_id": dep_id,
            "name": deps.get(dep_id, {}).get("name", dep_id),
            "mechanism": deps.get(dep_id, {}).get("mechanism"),
            "fields": [{**f, "selected": f["field_id"] in chosen} for f in registry if f["source_dependency_id"] == dep_id],
        })
    contract_doc = contract(selected) if selected else None
    preview_doc = preview(selected, contract_doc, operation_id) if selected else None
    return {
        "products": [{"product_id": p["product_id"], "name": p["name"], "status": p["status"]} for p in products],
        "product": selected and {**selected, "purpose_label": PURPOSES.get(selected["purpose"], selected["purpose"])},
        "line": selected and (selected.get("product_line") or selected["product_id"]),
        "lifecycle": list(LIFECYCLE),
        "contract": public(contract_doc),
        "preview": preview_doc,
        "wire": wire(selected, contract_doc, preview_doc) if selected else None,
        "operation_id": operation_id,
        "sources": sources,
    }


# --- the Studio's pages ------------------------------------------------------------------------------

TIER_ORDER = ("standard", "premium", "event", "action")
NEXT_STATUS = {"validated": "sandbox", "sandbox": "certified", "certified": "live"}  # the desk's promotions (one step)
# what each status is called where a customer would see it: live, or a sandbox beta
MARKET = {"live": "live", "sandbox": "sandbox_beta", "certified": "sandbox_beta"}
STEPS = [("product", "Product"), ("sources", "Sources"), ("contract", "Contract"), ("policy", "Policy"),
         ("offer", "Offer"), ("release", "Release")]
LEGAL_BASES = ("legitimate_interest", "contract", "consent")


def line_of(product: dict) -> str:
    return product.get("product_line") or product["product_id"]


def _tiers(docs: list[dict]) -> list[dict]:
    return sorted(docs, key=lambda p: TIER_ORDER.index(p["tier"]) if p["tier"] in TIER_ORDER else len(TIER_ORDER))


def _studio_made(p: dict) -> bool:
    return (p.get("origin") or {}).get("kind") == "studio"


def _line_name(docs: list[dict]) -> str:
    standard = next((p for p in docs if p["tier"] == "standard"), docs[0])
    return standard["name"].removesuffix(" (premium)")


def registry_by_id(db) -> dict[str, dict]:
    return {f["field_id"]: f for f in db["field_registry"].find({}, {"_id": 0})}


def holds(db, family: str) -> bool:
    """Whether any fact record holds this family: an array with an entry, or a current-state object."""
    return db["subscriber_facts"].find_one({"$or": [{f"{family}.0": {"$exists": True}}, {family: {"$type": "object"}}]},
                                           {"_id": 1}) is not None


def lines(db) -> list[dict]:
    """The catalog (`/studio`): product lines, tiers stacked, in the portfolio's narrative order."""
    products = ordered(list(db["products"].find({}, {"_id": 0})), "product_id", PRODUCT_ORDER)
    by_line: dict[str, list[dict]] = {}
    for p in products:
        by_line.setdefault(line_of(p), []).append(p)
    out = []
    for line, docs in by_line.items():
        docs = _tiers(docs)
        adapter = adapter_for(docs[0])
        studio_made = any(_studio_made(p) for p in docs)
        draft = all(p["status"] == "draft" for p in docs)
        missing = missing_steps(db, docs, adapter) if studio_made and draft else []
        out.append({
            "line": line, "name": _line_name(docs), "api": api_of(docs[0]), "source_mode": docs[0].get("source_mode", "stored"),
            "api_label": adapter.name if adapter else (docs[0].get("camara_api") or "operator-defined"),
            "contract_mode": docs[0].get("contract_mode"), "delivery": docs[0].get("delivery"),
            "tiers": [{"product_id": p["product_id"], "tier": p["tier"], "name": p["name"], "status": p["status"], "market": MARKET.get(p["status"]),
                       "price": p.get("price")} for p in docs],
            "origin": "studio" if studio_made else "seed", "provenance": provenance(docs[0]),
            "kept": any((p.get("origin") or {}).get("kept_at") for p in docs),
            "composed_at": data.iso(next(((p.get("origin") or {}).get("composed_at") for p in docs if _studio_made(p)), None)),
            "href": f"/studio/{line}/{(missing[0]['step'] if missing else 'product') if draft else 'release'}",
        })
    return out


def registry_view(db, now: datetime | None = None) -> dict:
    """Stage 0 (`/studio/registry`): every field, where it comes from, who reads it, and whether it flows. A field that
    is exposable and flowing but read by nothing is an opportunity."""
    now = now or datetime.now(timezone.utc)
    workspace = data.workspace_processors()
    deps = {d["dependency_id"]: d for d in db["source_dependencies"].find({}, {"_id": 0})}
    marks = {i: watermark(d, workspace, now) for i, d in deps.items()}
    products = list(db["products"].find({}, {"_id": 0, "product_id": 1, "name": 1, "fields": 1, "status": 1}))
    families: dict[str, bool] = {}
    sources = []
    reg = sorted(registry_by_id(db).values(), key=lambda f: f["field_id"])
    for dep_id in sorted({f["source_dependency_id"] for f in reg}):
        rows = []
        for f in (x for x in reg if x["source_dependency_id"] == dep_id):
            fam = f["family"]
            if fam not in families:
                families[fam] = holds(db, fam)
            readers = [{"product_id": p["product_id"], "name": p["name"], "status": p["status"]}
                       for p in products if f["field_id"] in p.get("fields", [])]
            exposable = f["treatment"] == "direct" and bool(f.get("exposure_forms"))
            rows.append({**f, "readers": readers, "holding": families[fam],
                         "opportunity": exposable and families[fam] and not readers})
        mark = marks.get(dep_id) or {"state": "unknown"}
        sources.append({"dependency_id": dep_id, "name": deps.get(dep_id, {}).get("name", dep_id),
                        "mechanism": deps.get(dep_id, {}).get("mechanism"), "processor": deps.get(dep_id, {}).get("processor"),
                        "families": deps.get(dep_id, {}).get("families", []), "watermark": mark, "fields": rows})
    return {"now": data.iso(now), "sources": sources, "workspace_error": workspace.get("error"),
            "opportunities": [f["field_id"] for s in sources for f in s["fields"] if f["opportunity"]]}


def compose_options(db, field_id: str | None = None) -> dict:
    """`/studio/new`: the adapters a line can be composed on, and the fields an operator-defined line can select."""
    by_api: dict = {}
    for p in db["products"].find({}, {"_id": 0, "product_id": 1, "product_line": 1, "camara_api": 1}):
        by_api.setdefault(p.get("camara_api"), set()).add(line_of(p))
    adapters = []
    for a in ADAPTERS.values():
        if not a.composable:  # a request-time API is answered by its own adapter, seeded, not composed here
            continue
        c = contract({"camara_api": a.api, "api_version": a.contract[1]}) if a.contract else {"available": True}
        adapters.append({**a.to_dict(), "key": a.api or "operator-defined", "contract_available": c.get("available", False),
                         "contract_reason": c.get("reason"), "lines": sorted(by_api.get(a.api, set()))})
    reg = registry_by_id(db)
    eligible = [f for f in reg.values() if f["treatment"] == "direct" and f.get("exposure_forms")
                and f.get("storage_pattern") != "LV"]  # live fields are asked of their source, not read from the record
    return {"adapters": adapters, "fields": sorted(eligible, key=lambda f: f["field_id"]),
            "field": reg.get(field_id) if field_id else None, "reserved": ["new", "registry"], "tiers": ["standard", "premium"]}


def _field_row(f: dict, adapter, line_fields: set, premium: bool) -> dict:
    """One registry row on a line's Sources page: selected, locked (the CAMARA contract requires it), selectable or why not."""
    locked = adapter is not None and adapter.api is not None and f["field_id"] in adapter.standard_fields
    candidate_ids = {c.field_id for c in (adapter.extension_candidates if adapter else ()) if c.field_id}
    derivation = next((d for d in (adapter.derivations if adapter else ()) if d.field_id == f["field_id"]), None)
    reason = None
    if f["treatment"] == "restricted":
        reason = f"restricted ({f['sensitivity']}): never leaves the gateway"
    elif f["treatment"] == "derive_only" and not derivation:
        reason = "derive-only: leaves only through a declared derivation, and this API declares none for it"
    elif not f.get("exposure_forms") and not derivation:
        reason = "no exposure form in the registry"
    elif locked:
        reason = "required by the CAMARA contract" + (  # a derive-only standard field leaves only as its derivation
            f"; leaves only as {', '.join(derivation.produces)} ({derivation.derivation_id})"
            if f["treatment"] == "derive_only" and derivation else "")
    elif adapter is not None and adapter.api is not None:
        if f["field_id"] not in candidate_ids:
            reason = f"not part of {adapter.name}'s contract or its extensions"
        elif not premium:
            reason = "an extension field: add a premium tier to carry it"
    return {**f, "selected": f["field_id"] in line_fields or locked, "locked": locked,
            "candidate": f["field_id"] in candidate_ids, "selectable": reason is None,
            "reason": reason, "derivation": derivation and {"derivation_id": derivation.derivation_id,
                                                           "produces": list(derivation.produces),
                                                           "description": derivation.description}}


def missing_steps(db, docs: list[dict], adapter, reg: dict | None = None) -> list[dict]:
    """What is missing before Validate (the rail's list), each item linked to its step. The Validate step adds the
    pipeline and data checks; these are the composition's own."""
    reg = reg if reg is not None else registry_by_id(db)
    out = []
    head = docs[0]
    fields = list(dict.fromkeys(f for p in docs for f in p.get("fields", [])))
    if adapter is None:
        out.append({"step": "product", "text": f"No adapter is declared for {head.get('camara_api')!r}."})
        return out
    if adapter.api is None and not fields:
        out.append({"step": "sources", "text": "Select at least one field: an operator-defined product is exactly its fields."})
    if adapter.contract:
        c = contract(head)
        if not c.get("available"):
            out.append({"step": "contract", "text": f"{c.get('reason')}."})
    if not adapter.served:
        out.append({"step": "contract", "text": f"The answer service doesn't serve {adapter.name} yet: it needs its adapter."})
    for p in docs:
        if p["tier"] == "premium" and not p.get("extension_fields"):
            out.append({"step": "contract", "text": "A premium tier declares at least one extension field."})
    for fid in fields:
        f = reg.get(fid)
        if f and head["purpose"] not in f.get("allowed_purposes", []):
            out.append({"step": "policy", "text": f"{fid} isn't allowed for {PURPOSES.get(head['purpose'], head['purpose']).lower()}."})
    return out


def line_view(db, line: str, tier: str | None = None, operation_id: str | None = None) -> dict | None:
    """One line's pages (`/studio/{line}/…`): its tiers, the step it's on, every step's content and the state rail."""
    docs = _tiers(list(db["products"].find({"product_line": line}, {"_id": 0})))
    if not docs:
        one = db["products"].find_one({"product_id": line}, {"_id": 0})  # a product with no line yet is its own line
        if one is None or one.get("product_line"):
            return None
        docs = [one]
    adapter = adapter_for(docs[0])
    reg = registry_by_id(db)
    selected = next((p for p in docs if p["tier"] == tier), docs[0])
    studio_made = all(_studio_made(p) for p in docs)
    statuses = [p["status"] for p in docs]
    editable = studio_made and all(s in ("draft", "validated") for s in statuses)
    if not studio_made:
        read_only = "Seeded product: read-only in the Studio. Its truth is the seed files."
    elif not editable:
        read_only = "From sandbox on a product is read-only: a change is a new release."
    else:
        read_only = None
    line_fields = set(f for p in docs for f in p.get("fields", []))
    premium = any(p["tier"] == "premium" for p in docs)
    deps = {d["dependency_id"]: d for d in db["source_dependencies"].find({}, {"_id": 0})}
    sources = []
    for dep_id in sorted({f["source_dependency_id"] for f in reg.values()}):
        rows = [_field_row(f, adapter, line_fields, premium) for f in sorted(reg.values(), key=lambda x: x["field_id"])
                if f["source_dependency_id"] == dep_id]
        sources.append({"dependency_id": dep_id, "name": deps.get(dep_id, {}).get("name", dep_id),
                        "mechanism": deps.get(dep_id, {}).get("mechanism"), "fields": rows})
    # the line's own sources first: where its fields are, or could be, selected
    sources.sort(key=lambda s: not any(f["selected"] or f["selectable"] for f in s["fields"]))
    contract_doc = contract(selected, reg)
    preview_doc = preview(selected, contract_doc, operation_id)
    missing = missing_steps(db, docs, adapter, reg)
    # this line's history since it was last composed: a line id removed and composed again starts a new history (the
    # earlier lifetime stays in product_events, for the assistant)
    since = min(((p.get("origin") or {}).get("composed_at") for p in docs if (p.get("origin") or {}).get("composed_at")), default=None)
    flt = {"product_line": line, **({"at": {"$gte": since}} if since else {})}
    events = list(db["product_events"].find(flt, {"_id": 0}).sort("at", -1).limit(30))
    steps = []
    for key, label in STEPS:
        gaps = [m for m in missing if m["step"] == key]
        steps.append({"step": key, "label": label, "state": "missing" if gaps else ("next" if key == "release" else "done")})
    candidates = [{"name": c.name, "field_id": c.field_id, "note": c.note,
                   "declared": any(e["name"] == c.name for p in docs if p["tier"] == "premium" for e in p.get("extension_fields", [])),
                   "available": c.field_id is None or c.field_id in line_fields}
                  for c in (adapter.extension_candidates if adapter else ())]
    purposes = [{"purpose": k, "label": v, "allowed_by_all": all(k in reg.get(f, {}).get("allowed_purposes", []) for f in line_fields)}
                for k, v in PURPOSES.items()]
    return {
        "line": line, "name": _line_name(docs), "description": docs[0].get("description"),
        "api": api_of(docs[0]), "adapter": adapter.to_dict() if adapter else None, "source_mode": docs[0].get("source_mode", "stored"),
        "contract_mode": selected.get("contract_mode"), "origin": "studio" if studio_made else "seed",
        "provenance": provenance(docs[0]), "kept": any((p.get("origin") or {}).get("kept_at") for p in docs),
        "composed_at": data.iso(next(((p.get("origin") or {}).get("composed_at") for p in docs if _studio_made(p)), None)),
        "editable": editable, "read_only": read_only,
        "tiers": [{**p, "purpose_label": PURPOSES.get(p["purpose"], p["purpose"]),
                   "created_at": data.iso(p.get("created_at")),
                   "origin": {**(p.get("origin") or {}), "composed_at": data.iso((p.get("origin") or {}).get("composed_at")),
                              "kept_at": data.iso((p.get("origin") or {}).get("kept_at"))}}
                  for p in docs],
        "selected_tier": selected["tier"], "product_id": selected["product_id"],
        "lifecycle": list(LIFECYCLE),
        "sources": sources, "fields": sorted(line_fields),
        "contract": public(contract_doc), "preview": preview_doc, "wire": wire(selected, contract_doc, preview_doc),
        "openapi": contract_doc.get("_spec") if contract_doc.get("generated") else None,
        "candidates": candidates, "purposes": purposes, "legal_bases": list(LEGAL_BASES),
        "steps": steps, "missing": missing,
        "events": [{**e, "at": data.iso(e["at"])} for e in events],
        "release": release_view(docs, studio_made),
        "test": test_view(selected, reg),
        "access": access_view(db, docs),
    }


def access_view(db, docs: list[dict]) -> dict:
    """Access beyond the sandbox, on the Release page: every preproduction and production grant on the line's
    tiers (pending requests first, with Approve), the applications a production grant may go to, and which tiers are
    open where. Read here; approved and granted at the desk."""
    from services.dashboard.data.workspace import origin_label

    buyers = {b["buyer_id"]: b for b in db["buyers"].find({"kind": {"$in": ["application", "organisation", "partner"]}}, {"_id": 0})}

    def app_label(app_id: str) -> str:
        app = buyers.get(app_id) or {}
        org = (buyers.get(app.get("organisation_id")) or {}).get("name")
        return f"{org} · {app.get('name', app_id)}" if org else app.get("name", app_id)

    tiers = {p["product_id"]: p for p in docs}
    rows = list(db["grants"].find({"product_id": {"$in": list(tiers)}, "environment": {"$in": ["preproduction", "production"]}},
                                  {"_id": 0}))
    rows.sort(key=lambda g: (g["status"] != "pending", g["environment"], g["application_id"]))
    return {
        "grants": [{"grant_id": g["grant_id"], "application_id": g["application_id"], "application": app_label(g["application_id"]),
                    "product_id": g["product_id"], "tier": tiers[g["product_id"]]["tier"], "environment": g["environment"],
                    "status": g["status"], "test_only": g.get("test_only", False), "quota": g.get("quota"),
                    "rating_profile": g.get("rating_profile"), "origin_label": origin_label(g.get("origin")),
                    "requested_at": data.iso(g.get("requested_at")), "decided_at": data.iso(g.get("decided_at"))} for g in rows],
        "applications": [{"application_id": a["buyer_id"], "label": app_label(a["buyer_id"])}
                         for a in buyers.values() if a["kind"] == "application" and a.get("status") == "active" and a["buyer_id"] != STUDIO_APP],
        "orders": partner_orders(db, tiers, buyers, app_label),
        "preproduction_tiers": [p["product_id"] for p in docs if p["status"] in OPEN["preproduction"]],
        "production_tiers": [{"product_id": p["product_id"], "tier": p["tier"], "quota_default": p.get("quota_default"),
                              "rating_profile": p.get("rating_profile")} for p in docs if p["status"] == "live"],
    }


def _utc(ts):
    return ts if ts is None or ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def partner_orders(db, tiers: dict, buyers: dict, app_label) -> list[dict]:
    """A channel partner's TMF931 orders for the line's tiers, newest first: each item completed (the grant
    it made) or rejected (why), and whether the partner's listener was told. Placed at the desk's TMF931 door."""
    rows = []
    # a line composed again under the same ids is a new line: its predecessor's orders stay recorded, not listed here
    since = {pid: (p.get("origin") or {}).get("composed_at") for pid, p in tiers.items()}
    for o in db["partner_orders"].find({}, {"_id": 0}):
        items = [i for i in o["items"] if i.get("product_id") in tiers
                 and not (since.get(i["product_id"]) and _utc(o["received_at"]) < _utc(since[i["product_id"]]))]
        if not items:
            continue
        notified = o.get("notified") or {}
        rows.append({"order_id": o["order_id"], "partner": (buyers.get(o["partner_id"]) or {}).get("name", o["partner_id"]),
                     "external_id": o.get("external_id"), "received_at": data.iso(o.get("received_at")), "state": o["state"],
                     "items": [{"item_id": i["item_id"], "application": app_label(i.get("application_id") or ""),
                                "tier": tiers[i["product_id"]]["tier"], "state": i["state"], "reason": i.get("state_reason"),
                                "grant_id": i.get("grant_id")} for i in items],
                     "notified": {"status": notified.get("status"), "reason": notified.get("reason")}})
    return sorted(rows, key=lambda r: r["received_at"] or "", reverse=True)


def release_view(docs: list[dict], studio_made: bool) -> dict:
    """The Release page's state: one status for the line (its tiers move together), the last checks, the
    certification, and what can be done next."""
    statuses = sorted({p["status"] for p in docs})
    status = statuses[0] if len(statuses) == 1 else "mixed"
    head = docs[0]
    checks = (head.get("release") or {}).get("checks") or []
    cert = next((a for a in (head.get("release") or {}).get("approvals", []) if a.get("kind") == "gsma_certification"), None)
    nxt = NEXT_STATUS.get(status)
    blocked = None
    if not studio_made:
        blocked = "Seeded products are released by the seed files."
    elif nxt is None:
        blocked = "Validate first." if status == "draft" else ("Live: the last step of the lifecycle." if status == "live" else None)
    elif status == "validated" and not all(c["passed"] for c in checks if c["blocking"]):
        blocked = "A blocking check failed: validate again."
    elif nxt == "certified" and not all(any(a.get("kind") == "gsma_certification" for a in (p.get("release") or {}).get("approvals", [])) for p in docs):
        blocked = "Record the GSMA certification first."
    return {"status": status, "next": nxt, "checks": checks, "validated_at": data.iso((head.get("release") or {}).get("validated_at")),
            "certification": cert and {**cert, "recorded_at": data.iso(cert.get("recorded_at"))},
            "can_validate": studio_made and status in ("draft", "validated"),
            "can_certify": studio_made and status == "sandbox", "can_promote": bool(studio_made and nxt and not blocked),
            "blocked": blocked, "market": MARKET.get(status)}


def test_view(product: dict, registry: dict) -> dict:
    """The Sandbox test page (`/studio/{line}/test`): who may call this tier now, where, and its operations. A validated
    product answers only the operator's own test application, in sandbox (studio-default); from sandbox on, the story's
    applications too (sandbox-default or their grants); preproduction and production as the status opens them."""
    from services.dashboard.data.workspace import SCENARIO_APPLICATIONS
    from services.dashboard.scenarios import test_subscribers

    from services.dashboard.data.workspace import RETAIL_APPLICATIONS
    from sim.fiber_locations import SCRIPT

    status = product.get("status")
    envs = [env for env, statuses in OPEN.items() if status in statuses]
    adapter = adapter_for(product)
    by_location = bool(adapter) and adapter.identifier == "location"
    apps = ([STUDIO_APP] if status == "validated" else
            [*RETAIL_APPLICATIONS, *SCENARIO_APPLICATIONS, STUDIO_APP] if by_location else [*SCENARIO_APPLICATIONS, STUDIO_APP])
    return {"callable": bool(envs) and bool(api_root(product)), "product_id": product["product_id"],
            "environments": envs if status != "validated" else ["sandbox"], "applications": apps,
            "operations": operations(product, registry if generated_contract(product) else None),
            "identifier": adapter.identifier if adapter else "phoneNumber",
            "locations": [{"key": loc.key, "label": loc.label} for loc in SCRIPT] if by_location else [],
            "subscribers": test_subscribers(), "api_root": api_root(product)}


def draft_preview(db, line: str, tier: str | None = None, operation_id: str | None = None,
                  fields: list[str] | None = None, forms: dict | None = None) -> dict | None:
    """The Sources page's live preview: the response a tier would give with an unsaved selection, rendered
    by the same rules the desk saves with (a standard CAMARA tier keeps its locked fields; a premium tier's
    field-backed extensions follow their fields), nothing written. A candidate extension whose field is now selected
    but which the tier doesn't declare yet is shown as proposed: the Contract step declares it."""
    from services.desk.catalog import default_form, tier_fields  # pure functions: the desk's own rules, no writes

    docs = _tiers(list(db["products"].find({"product_line": line}, {"_id": 0})))
    if not docs:
        return None
    adapter = adapter_for(docs[0])
    if adapter is None:  # a line with no adapter has no live preview: said as an answer (the portfolio asks every line), not a 404
        return {"tier": tier or docs[0]["tier"], "tiers": [p["tier"] for p in docs], "fields": [], "proposed": [], "preview": None,
                "operations": [], "reason": f"No live preview: no adapter is declared for {docs[0].get('camara_api')!r}."}
    reg = registry_by_id(db)
    selected = next((p for p in docs if p["tier"] == tier), None) or next((p for p in docs if p["tier"] == "premium"), docs[0])
    chosen = [f for f in (fields if fields is not None else selected.get("fields", [])) if f in reg]
    hypo = {**selected, "fields": tier_fields(adapter, selected["tier"], chosen)}
    if adapter.api is None:
        given = forms or {}
        hypo["field_forms"] = {f: (given.get(f) if given.get(f) in reg[f].get("exposure_forms", []) else default_form(reg[f]))
                               for f in chosen if default_form(reg[f])}
    declared = [e for e in selected.get("extension_fields", []) if not e.get("field_id") or e["field_id"] in hypo["fields"]]
    proposed = []
    if selected["tier"] == "premium":
        names = {e["name"] for e in declared}
        proposed = [c for c in adapter.extension_candidates if c.field_id and c.field_id in hypo["fields"] and c.name not in names]
    hypo["extension_fields"] = declared + [{"name": c.name, "field_id": c.field_id} for c in proposed]
    contract_doc = contract(hypo, reg)
    return {"tier": selected["tier"], "tiers": [p["tier"] for p in docs], "fields": hypo["fields"],
            "proposed": [c.name for c in proposed], "preview": preview(hypo, contract_doc, operation_id),
            "operations": [{"operation_id": o["operation_id"], "method": o["method"], "path": o["path"]}
                           for o in (contract_doc.get("operations") or [])] if contract_doc.get("available") else [],
            "reason": None if contract_doc.get("available") else contract_doc.get("reason")}
