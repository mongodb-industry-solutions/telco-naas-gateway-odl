"""Call Forwarding Signal: is call forwarding active on the number, and which types.

Reads `call_forwarding` (current state, from provisioning's completed orders on the call-forwarding service;
ingest/sim_change, event_type forwarding_change): the service as it stands after the newest order.

  /unconditional-call-forwardings → {active}: whether unconditional forwarding is on
  /call-forwardings               → the active types, or ["inactive"] when none (the spec's array, minItems 1)

Provisioning is the system of record for the service, so a line with no forwarding order ever completed has none
active: it answers inactive, and the receipt says it was answered from absence (result.no_fact), with no as-of,
never a fabricated one. That differs from roaming, where the gateway has simply never been told (422).
"""

from __future__ import annotations

UNCONDITIONAL = "unconditional-call-forwardings"


def project(operation: str, record: dict) -> tuple[dict | list, dict | None]:
    state = record.get("call_forwarding")
    if operation == UNCONDITIONAL:
        return {"active": bool((state or {}).get("unconditional"))}, state
    return list((state or {}).get("types") or []) or ["inactive"], state
