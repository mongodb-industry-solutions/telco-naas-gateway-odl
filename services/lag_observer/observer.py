"""Lag observer: watch merges into subscriber_facts and log each newly arrived fact with the change event's wallTime.

Every family, from all three sources: the array families sim_changes (provisioning) and device_changes
(NEF/SCEF), and the current-state families roaming (NEF/SCEF) and legal_basis.<purpose> (consent platform). An array
family's arrival is an entry whose event_id the pre-image lacks; a current-state family's arrival is a changed
event_id (a late or replayed event changes nothing there, so it is never an arrival).

The second clock. Receipts use `merge_time` on the record; the lag panel uses `wallTime` from the
change stream. Both are cluster clocks; `event_time` is the source's (the clock discipline: source time is never replaced).

Arrivals are found by diffing the change's pre- and post-images (enabled on subscriber_facts by
`sim.estate load`), never by diffing against the current document: an observer that starts or resumes
late must not stamp old entries with a new wallTime. Images are requested `whenAvailable`; a missing one
is logged loudly and skipped, never a crash loop (pre-images expire after 24 h, or predate enablement).

One observation per arrival in `lag_observations`, `_id = event_id`, written with `$setOnInsert`: a resume
that re-delivers a change writes nothing new. `lag_ms` is signed and never clamped; a negative value means
the source clock is ahead.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from sim.identity import ESTATE_SIZE, msisdn, msisdn_hash

NAME = "lag-observer"
FAMILY = "sim_changes"
ARRAY_FAMILIES = ("sim_changes", "device_changes")
SOURCE_OF = {"sim_changes": "provisioning", "device_changes": "nef", "roaming": "nef", "legal_basis": "consent"}
OBSERVATIONS = "lag_observations"
OFFSETS = "stream_offsets"
TTL_DAYS = 30

# CAMARA SimSwap r3.3, sim-swap-subscriptions v0.3.0 (contracts/camara/sim-swap/r3.3/).
CAMARA_SWAPPED = "org.camaraproject.sim-swap-subscriptions.v0.swapped"
PREVIEW_SOURCE = "urn:agent-gateway-demo:lag-observer:ungoverned-preview"
PREVIEW_SUBSCRIPTION = "ungoverned-preview-no-subscription"

# Numbers at the edge: the store holds hashes; the synthetic estate can map them back for the
# preview only. In the emission service the number comes from the buyer's subscription.
_NUMBER_BY_HASH = {msisdn_hash(msisdn(n)): msisdn(n) for n in range(1, ESTATE_SIZE + 1)}


def _iso(ts: datetime) -> str:
    ts = ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _utc(ts: datetime) -> datetime:
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def arrivals(pre: dict, post: dict, family: str = FAMILY) -> tuple[list[dict], int]:
    """(entries in post but not in pre, number of entries trimmed out of the window), for an array family."""
    before = {e["event_id"] for e in pre.get(family, [])}
    after = {e["event_id"] for e in post.get(family, [])}
    new = [e for e in post.get(family, []) if e["event_id"] not in before]
    return new, len(before - after)


def state_arrivals(pre: dict, post: dict) -> list[tuple[str, dict]]:
    """(family, entry) for each current-state fact whose event_id changed: roaming, and legal_basis per purpose.
    Entries are normalised to {ts, event_id, via[, purpose]} so they are observed like array entries."""
    out = []
    new, old = post.get("roaming") or {}, pre.get("roaming") or {}
    if new.get("event_id") and new.get("event_id") != old.get("event_id"):
        out.append(("roaming", {"ts": new["as_of"], "event_id": new["event_id"], "via": new.get("via"),
                                **({"environment": new["environment"]} if new.get("environment") else {})}))
    before = pre.get("legal_basis") or {}
    for purpose, entry in (post.get("legal_basis") or {}).items():
        if entry.get("event_id") and entry.get("event_id") != (before.get(purpose) or {}).get("event_id"):
            out.append(("legal_basis", {"ts": entry["ts"], "event_id": entry["event_id"], "via": "consent",
                                        "purpose": purpose}))
    return out


def is_late(entry: dict, pre: dict, family: str = FAMILY) -> bool:
    """Arrived behind a newer fact already on the record."""
    previous = pre.get("as_of", {}).get(family)
    return previous is not None and _utc(entry["ts"]) < _utc(previous)


def observation(entry: dict, pre: dict, post: dict, wall_time: datetime, family: str = FAMILY) -> dict:
    late = is_late(entry, pre, family)
    doc = {
        "_id": entry["event_id"],
        "family": family,
        "subscriber_id": post["_id"],
        "event_time": entry["ts"],
        "wall_time": wall_time,
        "lag_ms": round((_utc(wall_time) - _utc(entry["ts"])).total_seconds() * 1000),  # signed, never clamped
        "late": late,
        "source": entry.get("via") or SOURCE_OF.get(family),
        "observed_by": NAME,
    }
    if entry.get("purpose"):
        doc["purpose"] = entry["purpose"]
    # merge_time advances only with as_of, so it is this entry's merge time only when the entry is the newest.
    merge_time = post.get("merge_time", {}).get(family)
    as_of = post.get("as_of", {}).get(family)
    if not late and merge_time is not None and as_of is not None and _utc(entry["ts"]) == _utc(as_of):
        doc["merge_time"] = merge_time
    return doc


def camara_preview(entry: dict, pre: dict, post: dict, family: str = FAMILY) -> dict | None:
    """The CAMARA SimSwap `swapped` CloudEvent this arrival would become, or None if it changes nothing.

    UNGOVERNED: no grant, no legal-basis check, no quota, no receipt, not delivered anywhere. A late
    arrival older than the record's as_of is not a new SIM swap, so it yields no notification.
    """
    if is_late(entry, pre, family) or _utc(entry["ts"]) != _utc(post["as_of"][family]):
        return None
    return {
        "id": entry["event_id"],
        "source": PREVIEW_SOURCE,
        "type": CAMARA_SWAPPED,
        "specversion": "1.0",
        "datacontenttype": "application/json",
        "time": _iso(entry["ts"]),  # when the occurrence happened: the source time
        "data": {
            "phoneNumber": _NUMBER_BY_HASH.get(post["identifiers"]["msisdn_hash"], "unknown-outside-estate"),
            "subscriptionId": PREVIEW_SUBSCRIPTION,
        },
    }


def log_line(obs: dict, trimmed: int) -> str:
    note = " (source clock ahead)" if obs["lag_ms"] < 0 else ""
    return (
        f"arrived event_id={obs['_id']} subscriber={obs['subscriber_id']} event_time={_iso(obs['event_time'])} "
        f"wall_time={_iso(obs['wall_time'])} lag_ms={obs['lag_ms']}{note} late={str(obs['late']).lower()} trimmed={trimmed} family={obs['family']}"
    )


def preview_line(event: dict) -> str:
    return "UNGOVERNED PREVIEW (CAMARA SimSwap r3.3 swapped; no grant, no legal basis, not delivered): " + json.dumps(event)


def handle(change: dict, observations) -> list[str]:
    """Process one change event; returns the lines to print. `observations` is the lag_observations collection."""
    pre, post = change.get("fullDocumentBeforeChange"), change.get("fullDocument")
    if pre is None or post is None:
        missing = " and ".join(n for n, d in (("pre-image", pre), ("post-image", post)) if d is None)
        return [f"SKIP    {missing} unavailable for {change.get('documentKey')} at {change.get('wallTime')}: "
                f"arrivals in this change are not observed (expired after 24 h, or written before images were enabled)"]
    found, trimmed = [], {}
    for family in ARRAY_FAMILIES:
        new, trimmed[family] = arrivals(pre, post, family)
        found += [(family, e) for e in new]
    found += state_arrivals(pre, post)
    if not found:
        return [f"noop    change on {post['_id']} with no new facts (trimmed={sum(trimmed.values())})"]
    lines = []
    for family, entry in found:
        obs = observation(entry, pre, post, change["wallTime"], family)
        result = observations.update_one({"_id": obs["_id"]}, {"$setOnInsert": obs}, upsert=True)
        if result.upserted_id is None:  # a resume re-delivered this change: nothing new is written
            lines.append(f"already observed event_id={obs['_id']}")
            continue
        lines.append(log_line(obs, trimmed.get(family, 0)))
        if family == FAMILY and (event := camara_preview(entry, pre, post)) is not None:
            lines.append(preview_line(event))
    return lines
