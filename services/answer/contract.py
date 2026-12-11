"""What the answer service reads from each product's contract, never typed from memory.

Per adapter (services/answer/adapters): the imported CAMARA definition (SIM Swap r3.3, Device Swap r4.3,
Device Roaming Status r1.2), or,
for an operator-defined product, the OpenAPI document generated from its fields. `Spec` reads from either: the
phone-number pattern, maxAge's bounds, each operation's request and response schemas and declared error codes, and
the base path its `servers` give. The module-level helpers (`spec`, `schemas`, `declared_codes`, `max_age`) are SIM
Swap r3.3's; sim-swap-subscriptions.yaml (v0.3.0) holds the subscriptions API's schemas. The contract
tests validate answers against the same files.
"""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path

import yaml
from jsonschema import Draft7Validator

from services.answer.adapters import ADAPTERS, adapter_for, api_of, operator_defined
from sim.kafka import REPO_ROOT

SPEC_PATH = REPO_ROOT / "contracts" / "camara" / "sim-swap" / "r3.3" / "sim-swap.yaml"
API_BASE = "/sim-swap/v2"  # the spec's server path under {apiRoot}
OPERATIONS = {"check": "CheckSimSwapInfo", "retrieve-date": "SimSwapInfo"}
# the APIs this service answers (an adapter that executes), and their path under {apiRoot}: SIM Swap,
# Device Swap and operator-defined too (operator-defined is the None key)
SERVED_APIS = {a.api: a.base for a in ADAPTERS.values() if a.served}


def api_root(product: dict) -> str | None:
    """Where a product is served: {apiRoot} = /p/{product_id}, then its API's path. None if not served here: an API
    with no executing adapter, or a push product (subscribed to, then delivered)."""
    if product.get("delivery") == "push" or api_of(product) not in SERVED_APIS:
        return None
    return f"/p/{product['product_id']}{SERVED_APIS[api_of(product)]}"


# Push products: the CAMARA subscriptions API, under the same {apiRoot} = /p/{product_id}. Kept apart from
# SERVED_APIS, which names what the Product call can call (answers); a push product is subscribed to, then delivered.
SUBSCRIPTIONS_PATH = REPO_ROOT / "contracts" / "camara" / "sim-swap" / "r3.3" / "sim-swap-subscriptions.yaml"
SUBSCRIPTION_APIS = {"sim-swap-subscriptions": "/sim-swap-subscriptions/v0.3"}


def subscriptions_root(product: dict) -> str | None:
    """Where a push product's subscriptions are managed (/p/{product_id}/sim-swap-subscriptions/v0.3). None if not."""
    base = SUBSCRIPTION_APIS.get(product.get("camara_api"))
    return f"/p/{product['product_id']}{base}" if base and product.get("delivery") == "push" else None


@cache
def subscriptions_spec() -> dict:
    return yaml.safe_load(SUBSCRIPTIONS_PATH.read_text(encoding="utf-8"))


@cache
def spec() -> dict:
    return yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))


class Spec:
    """One API's contract as the answer service reads it: an imported CAMARA definition or a generated one."""

    def __init__(self, doc: dict):
        self.doc = doc

    @property
    def schemas(self) -> dict:
        return self.doc["components"]["schemas"]

    @property
    def base(self) -> str:
        return self.doc["servers"][0]["url"].replace("{apiRoot}", "")

    def phone_pattern(self) -> re.Pattern:
        return re.compile(self.schemas["PhoneNumber"]["pattern"])

    def request_schema(self, operation: str) -> dict:
        ref = self.doc["paths"][f"/{operation}"]["post"]["requestBody"]["content"]["application/json"]["schema"]
        return self.schemas[ref["$ref"].rsplit("/", 1)[1]] if "$ref" in ref else ref

    def max_age(self, operation: str) -> dict | None:
        """maxAge's bounds when the operation's request takes one (check; an operator-defined boolean time field)."""
        m = self.request_schema(operation).get("properties", {}).get("maxAge")
        return None if m is None else {"minimum": m["minimum"], "maximum": m["maximum"], "default": m["default"]}

    def strict(self, operation: str) -> bool:
        return self.request_schema(operation).get("additionalProperties") is False

    def properties(self, operation: str) -> set[str]:
        return set(self.request_schema(operation).get("properties", {}))

    def complies(self, value, name: str) -> bool:
        """Whether `value` is valid against the definition's schema `name` (OpenAPI 3.0 read as JSON Schema, formats
        checked): Device Roaming Status's device object, whose identifiers each have their own schema."""
        validators = self.__dict__.setdefault("_validators", {})
        if name not in validators:
            validators[name] = Draft7Validator(json_schema(self.doc, {"$ref": f"#/components/schemas/{name}"}),
                                               format_checker=Draft7Validator.FORMAT_CHECKER)
        return not any(True for _ in validators[name].iter_errors(value))

    def declared_codes(self, operation: str) -> dict[int, set[str]]:
        """{HTTP status: error codes} the definition declares for the operation."""
        out: dict[int, set[str]] = {}
        for status, response in self.doc["paths"][f"/{operation}"]["post"]["responses"].items():
            if not str(status).isdigit() or int(status) < 400:
                continue
            ref = response.get("$ref", "")
            resolved = self.doc["components"]["responses"][ref.rsplit("/", 1)[1]] if ref else response
            schema = resolved["content"]["application/json"]["schema"]
            codes = set()
            for part in schema.get("allOf", [schema]):
                if "$ref" in part:
                    part = self.schemas[part["$ref"].rsplit("/", 1)[1]]
                codes |= set(part.get("properties", {}).get("code", {}).get("enum", []))
            out[int(status)] = codes
        return out


def json_schema(doc: dict, schema: dict) -> dict:
    """An OpenAPI 3.0 schema from `doc` as JSON Schema: $ref resolved, `nullable` as a null type, examples dropped."""
    if "$ref" in schema:
        return json_schema(doc, doc["components"]["schemas"][schema["$ref"].rsplit("/", 1)[1]])
    out = {k: (json_schema(doc, v) if isinstance(v, dict) else v) for k, v in schema.items() if k not in ("nullable", "example")}
    if "properties" in schema:
        out["properties"] = {k: json_schema(doc, v) for k, v in schema["properties"].items()}
    for key in ("allOf", "anyOf", "oneOf"):
        if key in schema:
            out[key] = [json_schema(doc, s) for s in schema[key]]
    if schema.get("nullable") and "type" in out:
        out["type"] = [out["type"], "null"]
    return out


@cache
def _imported(path: str) -> Spec:
    return Spec(yaml.safe_load(Path(path).read_text(encoding="utf-8")))


def spec_for(product: dict, registry: dict | None = None) -> Spec | None:
    """The product's contract: its API's imported definition, or the one generated from its fields (operator-defined:
    `registry` is the field registry by field_id). None when no adapter executes its API."""
    adapter = adapter_for(product)
    if adapter is None or not adapter.served:
        return None
    if adapter.contract is None:
        return Spec(operator_defined.openapi(product, registry or {}))
    directory, pin, filename = adapter.contract
    return _imported(str(REPO_ROOT / "contracts" / adapter.contract_root / directory / pin / filename))


def schemas() -> dict:
    return spec()["components"]["schemas"]


@cache
def phone_pattern() -> re.Pattern:
    return re.compile(schemas()["PhoneNumber"]["pattern"])


@cache
def correlator_pattern() -> re.Pattern:
    return re.compile(schemas()["XCorrelator"]["pattern"])


COMMONALITIES_5XX = {500: {"INTERNAL"}, 503: {"UNAVAILABLE"}, 504: {"TIMEOUT"}}  # generic; undocumented by default


def declared_codes(operation: str) -> dict[int, set[str]]:
    """{HTTP status: error codes} the imported spec declares for the operation (`check`, `retrieve-date`)."""
    responses = spec()["paths"][f"/{operation}"]["post"]["responses"]
    out: dict[int, set[str]] = {}
    for status, response in responses.items():
        if not status.isdigit() or int(status) < 400:
            continue
        ref = response.get("$ref", "")
        resolved = spec()["components"]["responses"][ref.rsplit("/", 1)[1]] if ref else response
        schema = resolved["content"]["application/json"]["schema"]
        codes = set()
        for part in schema.get("allOf", [schema]):
            codes |= set(part.get("properties", {}).get("code", {}).get("enum", []))
        out[int(status)] = codes
    return out


def operations(product: dict, registry: dict | None = None) -> list[dict]:
    """The product's operations as a caller sees them (the console's Product call): id, method and path, what it asks,
    and maxAge's bounds when it takes one. Empty when the product isn't served here."""
    adapter = adapter_for(product)
    own = spec_for(product, registry) if api_root(product) else None
    if own is None:
        return []
    return [{"id": o.path, "label": f"POST /{o.path}", "asks": o.asks, "max_age": own.max_age(o.path)} for o in adapter.operations]


def allowed_codes(product: dict, operation: str, registry: dict | None = None) -> dict[int, set[str]]:
    """What may appear on the wire for this product: the operation's declared codes (its own contract's), the
    product's declared extension_errors, and Commonalities' generic 5xx (nothing else, and nothing about
    the subscriber)."""
    own = spec_for(product, registry)
    declared = own.declared_codes(operation) if own else declared_codes(operation)
    out = {status: set(codes) for status, codes in declared.items()}
    for status, codes in COMMONALITIES_5XX.items():
        out.setdefault(status, set()).update(codes)
    for e in product.get("extension_errors", []):
        out.setdefault(e["status"], set()).add(e["code"])
    return out


@cache
def max_age() -> dict:
    """{'minimum': 1, 'maximum': 2400, 'default': 240} from CreateCheckSimSwap.maxAge."""
    m = schemas()["CreateCheckSimSwap"]["properties"]["maxAge"]
    return {"minimum": m["minimum"], "maximum": m["maximum"], "default": m["default"]}
