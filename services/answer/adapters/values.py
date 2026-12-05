"""Reading a registry field from a fact record, and the extension values a premium tier declares.

One rule for every adapter, the same the emitter uses for a premium push (services/emission/emitter.py `event`): an
extension field leaves only if the product's allow-list (`fields`) holds its `field_id`, and its value is read from
the record by that id. `as_of.<family>` is the family's as-of; `<family>.<attr>` is the attribute of the entry the
answer is about (a windowed family: the change the answer reports) or of the current state (a current-state family).
receiptRef, dataStatus and watermarkAgeMs are the operator's evidence, never the subscriber's.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sim.envelope import utc_iso


DEFAULT_LOOKBACK_H = 240  # CreateCheckSimSwap.maxAge's default (a test keeps it equal to the contract's)


def utc(ts: datetime | None) -> datetime | None:
    return None if ts is None else (ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc))


def wire(value):
    """A value as it goes on the wire: dates as RFC 3339 with milliseconds and Z."""
    return utc_iso(utc(value)) if isinstance(value, datetime) else value


def entries(record: dict, family: str) -> list[dict]:
    """A windowed family's entries, oldest first (only those with a source time)."""
    return sorted((e for e in record.get(family) or [] if isinstance(e, dict) and e.get("ts")), key=lambda e: utc(e["ts"]))


def field_value(record: dict, field_id: str, entry: dict | None = None, purpose: str | None = None,
                entry_family: str | None = None):
    """The raw value of one registry field for this record, or None. `entry` is the windowed entry the answer is about;
    it applies only to its own family (`entry_family`): any other family reads its own newest entry (a current-state
    family, its state), so a SIM Swap premium answer's device change is the device's, never the SIM change's."""
    head, _, rest = field_id.partition(".")
    if head == "as_of":
        return (record.get("as_of") or {}).get(rest)
    family = record.get(head)
    if isinstance(family, list):
        own = entry is not None and (entry_family is None or entry_family == head)
        chosen = entry if own else (entries(record, head) or [None])[-1]
        return (chosen or {}).get(rest)
    if head == "legal_basis":  # per purpose: the product's
        return ((family or {}).get(purpose) or {}).get(rest)
    return (family or {}).get(rest) if isinstance(family, dict) else None


def data_status(facts: dict) -> str:
    """STALE beyond the product's objective; with no objective (best effort), STALE whenever not current."""
    if "objective_ms" in facts:
        return "STALE" if facts["beyond"] else "CURRENT"
    return "CURRENT" if facts["state"] == "FRESH" else "STALE"


def swapped(record: dict, now: datetime, max_age_h: int | None = None, event_is_swap: bool = False) -> bool:
    """Whether the SIM was changed within the look-back (maxAge, or the contract's default of 240 h); an event that is
    itself a SIM change says so whatever its age (a late or replayed event is still a swap being reported)."""
    since = now - timedelta(hours=max_age_h if max_age_h is not None else DEFAULT_LOOKBACK_H)
    return event_is_swap or any(utc(e["ts"]) >= since for e in entries(record, "sim_changes"))


def standard_push_values(product: dict, record: dict, family: str, now: datetime) -> dict:
    """What a standard subscription's event carries beside the CAMARA `subscriptionId`: the standard request answer's own
    field(s), so any request product can be made a subscription. SIM Swap: `swapped`, true, because the event
    is itself a SIM change; it leaves with `sim_changes.ts` and is never sent without it."""
    if family == "sim_changes" and "sim_changes.ts" in product.get("fields", []):
        return {"swapped": swapped(record, now, event_is_swap=True)}
    return {}


def extension_values(product: dict, record: dict, entry: dict | None, receipt_id: str, facts: dict,
                     entry_family: str | None = None, now: datetime | None = None, max_age_h: int | None = None) -> dict:
    """{name: value or None} for each declared extension field, field-driven: never a value outside the allow-list.
    `entry` belongs to `entry_family` (the adapter's); a field of another family reads its own newest entry. `swapped`
    is the one computed field (it has no field of its own; it leaves with `sim_changes.ts`): on a pull answer the same
    look-back as the standard `swapped` (maxAge), on a push event true when the event is a SIM change, else the
    contract's default look-back from `now`. The push premium carries it because it has no maxAge to state."""
    allowed = set(product.get("fields", []))
    status = data_status(facts)
    out = {}
    for ext in product.get("extension_fields", []):
        name, field = ext["name"], ext.get("field_id")
        if name == "swapped":
            out[name] = swapped(record, now or datetime.now(timezone.utc), max_age_h, entry_family == "sim_changes" and product.get("delivery") == "push")                 if "sim_changes.ts" in allowed else None
        elif field:
            out[name] = wire(field_value(record, field, entry, product.get("purpose"), entry_family)) if field in allowed else None
        elif name == "receiptRef":
            out[name] = receipt_id
        elif name == "dataStatus":
            out[name] = status  # on every premium answer: how current it is, never inferred from absence
        elif name == "watermarkAgeMs":
            out[name] = facts.get("watermark_age_ms") if status == "STALE" else None
        else:
            out[name] = None
    return out
