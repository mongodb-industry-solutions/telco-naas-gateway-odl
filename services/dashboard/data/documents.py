"""Data-model popups: the live document behind a region, read-only and allow-listed.

`document(db, collection, key)` returns one document exactly as stored (Extended JSON, relaxed), with the schema
that governs it. Only the collections below can be read, each by its own key,
with `find_one`; nothing else is reachable. Fact records hold hashes only. A dead-letter document keeps the
rejected envelope as it came, which may hold a raw identifier (an adapter that skipped the receiver): those values
are redacted before it leaves (REDACT), at any depth.
"""

from __future__ import annotations

import json

from bson import json_util

# collection -> (key field, schema file or None, the collection's name in the data model's numbering)
SOURCES = {
    "products": ("product_id", "schemas/products.schema.json", "3.1 products"),
    "field_registry": ("field_id", "schemas/field_registry.schema.json", "3.2 field_registry"),
    "source_dependencies": ("dependency_id", "schemas/source_dependencies.schema.json", "3.3 source_dependencies"),
    "buyers": ("buyer_id", "schemas/buyers.schema.json", "4.1 buyers"),
    "grants": ("grant_id", "schemas/grants.schema.json", "4.2 grants"),
    "subscriber_facts": ("identifiers.msisdn_hash", "schemas/subscriber_facts.schema.json", "2 subscriber_facts"),
    "ingest_dlq": ("_id", None, "2 Operational collections"),
    "receipts": ("receipt_id", "schemas/receipts.schema.json", "5.1 receipts"),
    "credential_events": ("event_id", "schemas/credential_events.schema.json", "4.1b credential_events"),
    "usage_rollups": ("rollup_id", "schemas/usage_rollups.schema.json", "5.4 usage_rollups"),  # _id is the string key
}


REDACT = frozenset({"msisdn", "phoneNumber", "gpsi"})  # raw subscriber identifiers
REDACTED = "«redacted»"


def redact(node):
    """A copy with every REDACT key's value replaced, at any depth."""
    if isinstance(node, dict):
        return {k: (REDACTED if k in REDACT else redact(v)) for k, v in node.items()}
    if isinstance(node, list):
        return [redact(v) for v in node]
    return node


def document(db, collection: str, key: str) -> dict | None:
    if collection not in SOURCES:
        return None
    field, schema, _ = SOURCES[collection]
    value: object = key
    if field == "rollup_id":  # a rollup's _id is its key, a string
        field = "_id"
    elif field == "_id":
        from bson import ObjectId
        from bson.errors import InvalidId

        try:
            value = ObjectId(key)
        except InvalidId:
            return None
    doc = db[collection].find_one({field: value})
    if doc is None:
        return None
    stored = json.loads(json_util.dumps(doc, json_options=json_util.RELAXED_JSON_OPTIONS))
    return {"collection": collection, "key_field": field, "key": key, "schema": schema,
            "document": redact(stored) if collection == "ingest_dlq" else stored}
