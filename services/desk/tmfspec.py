"""TM Forum Open API definitions as validators: an imported OpenAPI file's
`components.schemas` read as JSON Schema, with OpenAPI's discriminators enforced. TMF931 (the partner's order) and
TMF635 (the partner's usage) both check what they accept and answer with it."""

from __future__ import annotations

import json
from contextvars import ContextVar
from functools import cache
from pathlib import Path

import yaml
from jsonschema import Draft7Validator, validators


@cache
def spec(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


_seen: ContextVar[set] = ContextVar("tmf_discriminators")


def _discriminator(validator, discriminator, instance, schema):
    """OpenAPI's discriminator, read as validation: an object whose `@type` the mapping names is also checked against
    that schema (once per object and target; the mapped schemas extend the base, which names them again)."""
    if not validator.is_type(instance, "object"):
        return
    target = (discriminator.get("mapping") or {}).get(instance.get(discriminator.get("propertyName")))
    seen = _seen.get(None)
    if not target or seen is None or (id(instance), target) in seen:
        return
    seen.add((id(instance), target))
    yield from validator.descend(instance, {"$ref": target})


TmfValidator = validators.extend(Draft7Validator, {"discriminator": _discriminator})


@cache
def _definitions(path: Path) -> dict:
    """The spec's components.schemas as JSON Schema definitions: references kept (TMF's schemas refer to each other in
    cycles), rewritten from #/components/schemas/ to #/definitions/."""
    text = json.dumps(spec(path)["components"]["schemas"]).replace('"#/components/schemas/', '"#/definitions/')
    return json.loads(text)


@cache
def _validator(path: Path, name: str) -> Draft7Validator:
    return TmfValidator({"$ref": f"#/definitions/{name}", "definitions": _definitions(path)},
                        format_checker=Draft7Validator.FORMAT_CHECKER)


def problems(path: Path, instance, name: str) -> list[str]:
    """Where `instance` breaks the spec's schema `name` (with its discriminators), as short sentences; [] if valid."""
    token = _seen.set(set())
    try:
        errors = sorted(_validator(path, name).iter_errors(instance), key=lambda e: list(e.absolute_path))
    finally:
        _seen.reset(token)
    found = [f"{'/'.join(str(p) for p in e.absolute_path) or '(the document)'}: {e.message}" for e in errors]
    return list(dict.fromkeys(found))  # a base schema and its discriminator's target can say the same thing
