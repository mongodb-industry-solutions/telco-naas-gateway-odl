"""Subscriber view (`/subscriber/{hash}`): one product-scoped fact record, masked.

Reads `subscriber_facts` by `identifiers.msisdn_hash`, the dependencies' watermarks (through portfolio) and
the receipts about this line. Writes nothing. The number is shown only for the narrative subscribers, whose
synthetic numbers (Ofcom drama range) the console can derive at the edge; the store holds hashes only.
"""

from __future__ import annotations

from datetime import datetime, timezone

from services.dashboard import data
from services.dashboard.data import portfolio
from sim.identity import NARRATIVE, msisdn, msisdn_hash

FAMILY_LABELS = {"sim_changes": "SIM changes", "device_changes": "Device changes", "roaming": "Roaming",
                 "legal_basis": "Legal basis", "sessions.measurements": "QoS measurements"}
TIMELINE_LIMIT = 50
EDGE = {msisdn_hash(msisdn(n)): msisdn(n) for n in NARRATIVE}  # numbers at the edge, narrative set only


def _utc(ts: datetime | None) -> datetime | None:
    return ts if ts is None or ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def subscriber(db, msisdn_hash_: str, now: datetime | None = None) -> dict | None:
    doc = db["subscriber_facts"].find_one({"identifiers.msisdn_hash": msisdn_hash_})
    if not doc:
        return None
    p = portfolio.portfolio(db, now)
    by_family = {f: d for d in p["dependencies"] for f in d.get("families", [])}
    as_of, merge_time = doc.get("as_of") or {}, doc.get("merge_time") or {}
    families = []
    for fam in sorted(set(as_of) | set(merge_time)):
        a, m = _utc(as_of.get(fam)), _utc(merge_time.get(fam))
        dep = by_family.get(fam, {})
        families.append({"family": fam, "label": FAMILY_LABELS.get(fam, fam), "as_of": data.iso(a), "merge_time": data.iso(m),
                         "source_lag_ms": round((m - a).total_seconds() * 1000) if a and m else None,
                         "dependency": dep.get("name"), "watermark": (dep.get("watermark") or {}).get("state") or "unknown",
                         "watermark_age_ms": (dep.get("watermark") or {}).get("age_ms")})
    changes = list(reversed(doc.get("sim_changes") or []))[:TIMELINE_LIMIT]
    names = {x["product_id"]: x["name"] for x in db["products"].find({}, {"_id": 0, "product_id": 1, "name": 1})}
    receipts = list(db["receipts"].find({"subscriber_ref": msisdn_hash_}, {"_id": 0}).sort("ts", -1).limit(TIMELINE_LIMIT))
    return {
        "subscriber_id": doc["_id"],
        "msisdn_hash": msisdn_hash_,
        "number": EDGE.get(msisdn_hash_),
        "persona": "Ana" if msisdn_hash_ == msisdn_hash(msisdn(1)) else None,
        "current_iccid_hash": (doc.get("identifiers") or {}).get("current_iccid_hash"),
        "families": families,
        "sim_changes": [{"ts": data.iso(_utc(c.get("ts"))), "channel": c.get("channel"), "via": c.get("via"), "event_id": c.get("event_id")} for c in changes],
        "sim_changes_total": len(doc.get("sim_changes") or []),
        "legal_basis": [{"purpose": portfolio.PURPOSES.get(k, k), "basis": (v.get("basis") or "").replace("_", " "), "status": v.get("status"),
                         "version": v.get("version"), "ts": data.iso(_utc(v.get("ts")))} for k, v in (doc.get("legal_basis") or {}).items()],
        "receipts": [{"receipt_id": r["receipt_id"], "kind": r["kind"], "ts": data.iso(_utc(r.get("ts"))), "application_id": r.get("application_id"),
                      "product": names.get(r["product_id"], r["product_id"]), "authorization": (r.get("authorization") or {}).get("decision"),
                      "transport": (r.get("transport") or {}).get("state")} for r in receipts],
    }
