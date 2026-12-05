"""The event envelope for provisioning orders (SIM changes and call-forwarding changes), and its validators.

The payload is source-native: a TM Forum product-order state-change
notification, a documented subset of TMF622 v4.0.0 (schemas/provisioning-order-state-change.schema.json).
The ingest pipeline projects it to the fact fields; nothing here pre-projects.

Every timestamp passed in is a clock reading taken by the caller when the thing happened;
nothing here invents or shifts time.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from jsonschema import Draft7Validator

from sim.identity import msisdn_hash, sha256
from sim.kafka import REPO_ROOT

ENVELOPE_SCHEMA = REPO_ROOT / "schemas" / "event-envelope.schema.json"
PAYLOAD_SCHEMA = REPO_ROOT / "schemas" / "provisioning-order-state-change.schema.json"
SCHEMA_VERSION = "2"  # "1" (a pre-projected payload) is retired; ingest sends it to the DLQ

# Topic names: the three topic names are defined here, and nowhere else.
ORDER_STATE_TOPIC = "provisioning.order-state"
LEGACY_ORDER_STATE_TOPIC = "provisioning.sim-change"  # an earlier name of the order-state topic; scripts/topics.py recreate removes it, nothing else names it
NEF_TOPIC, CONSENT_TOPIC = "nef.monitoring", "consent.changes"
TOPICS = (ORDER_STATE_TOPIC, NEF_TOPIC, CONSENT_TOPIC)  # the three doors
TOPIC_PARTITIONS = 1
TOPIC_RETENTION_MS = 7 * 24 * 3600 * 1000  # 7 days: long enough to replay a week, short enough to stay inside the plan

CHANNELS = ("retail", "care_line", "self_serve", "dealer", "unknown")  # subscriber_facts schema enum
# The call-forwarding service's types, as CAMARA Call Forwarding Signal names them (CallForwardingSignal's enum less
# 'inactive', which is what no active type means): the order's characteristic values, projected as they are.
FORWARDING_TYPES = ("unconditional", "conditional_busy", "conditional_not_reachable", "conditional_no_answer")
ENVIRONMENTS = ("sandbox", "preproduction", "production")  # travels in the envelope

# The source's sales channels: stable code (TMF RelatedChannel.id) and display name (informational).
# The pipeline keys on the code; "unknown" is what an unmapped or unspecified code projects to.
TMF_CHANNELS = {
    "retail": ("retail", "Retail Store"),
    "care_line": ("care_line", "Care Line"),
    "self_serve": ("self_serve", "Self Service App"),
    "dealer": ("dealer", "Dealer"),
    "unknown": ("unspecified", "Unspecified"),
}


def utc_iso(ts: datetime) -> str:
    return ts.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def order_state_change(subscriber_id: str, completed_at: str, notified_at: str, channel: str) -> dict:
    """TMF622 ProductOrderStateChangeEvent (subset) for a completed SIM-change order.

    The ICCID is hashed here, at the edge: the source's adapter is where an operator tokenises
    identifiers. orderDate = completionDate: the simulated order completes when placed (one reading).
    """
    channel_id, channel_name = TMF_CHANNELS[channel]
    return {
        "eventId": str(uuid.uuid4()),
        "eventTime": notified_at,
        "eventType": "ProductOrderStateChangeEvent",
        "event": {
            "productOrder": {
                "id": f"PO-{uuid.uuid4()}",
                "state": "completed",
                "orderDate": completed_at,
                "completionDate": completed_at,
                "channel": [{"id": channel_id, "name": channel_name, "role": "salesChannel"}],
                "relatedParty": [{"id": f"party-{subscriber_id}", "role": "customer", "@referredType": "Individual"}],
                "productOrderItem": [{
                    "id": "1",
                    "action": "modify",
                    "state": "completed",
                    "product": {
                        "name": "SIM",
                        "productCharacteristic": [{
                            "name": "ICCID",
                            "valueType": "string",
                            "value": sha256(f"synthetic-iccid:{subscriber_id}:{completed_at}"),
                        }],
                    },
                }],
            }
        },
    }


def forwarding_order(subscriber_id: str, completed_at: str, notified_at: str, types: tuple[str, ...], channel: str) -> dict:
    """TMF622 ProductOrderStateChangeEvent (subset) for a completed change to the call-forwarding service.

    The order item is the service as it stands after the order: one `forwardingType` characteristic per active type
    (action modify), or none (action delete: forwarding switched off). The pipeline reads the characteristics, not the
    action, so the fact is the resulting state, never a diff.
    """
    channel_id, channel_name = TMF_CHANNELS[channel]
    order = order_state_change(subscriber_id, completed_at, notified_at, channel)
    order["event"]["productOrder"]["productOrderItem"] = [{
        "id": "1",
        "action": "modify" if types else "delete",
        "state": "completed",
        "product": {
            "name": "CallForwarding",
            "productCharacteristic": [{"name": "forwardingType", "valueType": "string", "value": t} for t in types],
        },
    }]
    return order


def forwarding_change(
    subscriber_id: str,
    e164: str,
    event_time: datetime,
    types: tuple[str, ...] | list[str] = ("unconditional",),
    received_time: datetime | None = None,
    channel: str = "self_serve",
    environment: str = "sandbox",
) -> dict:
    """One forwarding_change envelope: the call-forwarding service after a completed order. `types` empty
    is forwarding off. Same topic, same envelope and same idempotency key as a SIM change."""
    types = tuple(dict.fromkeys(types))
    unknown = [t for t in types if t not in FORWARDING_TYPES]
    if unknown:
        raise ValueError(f"forwarding types {unknown} not in {FORWARDING_TYPES}")
    if environment not in ENVIRONMENTS:
        raise ValueError(f"environment {environment!r} not in {ENVIRONMENTS}")
    completed_at, notified_at = utc_iso(event_time), utc_iso(received_time or event_time)
    payload = forwarding_order(subscriber_id, completed_at, notified_at, types, channel)
    return {
        "event_id": f"provisioning:{payload['eventId']}",
        "source": "provisioning",
        "event_type": "forwarding_change",
        "event_time": completed_at,
        "received_time": notified_at,
        "subject": {"msisdn_hash": msisdn_hash(e164), "subscriber_id": subscriber_id},
        "environment": environment,
        "payload": payload,
        "schema_version": SCHEMA_VERSION,
    }


def sim_change(
    subscriber_id: str,
    e164: str,
    event_time: datetime,
    received_time: datetime | None = None,
    channel: str = "retail",
    environment: str = "sandbox",
) -> dict:
    """One sim_change envelope. The raw number is hashed here and goes no further.

    environment: narrative scenarios and harness traffic are sandbox; the ambient generator (production
    monitor) stamps production.

    event_time is the order's completionDate (when the SIM change became true at the source);
    received_time is when the adapter published the notification (its eventTime).
    """
    if channel not in CHANNELS:
        raise ValueError(f"channel {channel!r} not in {CHANNELS}")
    if environment not in ENVIRONMENTS:
        raise ValueError(f"environment {environment!r} not in {ENVIRONMENTS}")
    completed_at, notified_at = utc_iso(event_time), utc_iso(received_time or event_time)
    payload = order_state_change(subscriber_id, completed_at, notified_at, channel)
    return {
        "event_id": f"provisioning:{payload['eventId']}",
        "source": "provisioning",
        "event_type": "sim_change",
        "event_time": completed_at,
        "received_time": notified_at,
        "subject": {"msisdn_hash": msisdn_hash(e164), "subscriber_id": subscriber_id},
        "environment": environment,
        "payload": payload,
        "schema_version": SCHEMA_VERSION,
    }


def envelope_validator() -> Draft7Validator:
    schema = json.loads(ENVELOPE_SCHEMA.read_text(encoding="utf-8"))
    return Draft7Validator(schema, format_checker=Draft7Validator.FORMAT_CHECKER)


def payload_validator() -> Draft7Validator:
    schema = json.loads(PAYLOAD_SCHEMA.read_text(encoding="utf-8"))
    return Draft7Validator(schema, format_checker=Draft7Validator.FORMAT_CHECKER)
