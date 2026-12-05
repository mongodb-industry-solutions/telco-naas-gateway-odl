"""The Agents view, read-only: every agent calling the gateway, by the four IPOE pillars.

- **Identity:** the principal, its application, organisation and partner, its purpose and environments, its door
  (MCP or REST, from the fleet's script) and its credential (provisioned or rotated, from credential_events).
- **Policy:** its status (the kill switch), its allow-list, its rate limit and this minute's use, and its
  application's grants with today's use.
- **Observability:** its own calls (receipts by principal, the last RECENT_MIN minutes): answered and refused, with
  the reason; the fleet process's own view (watching, its tools).
- **Evidence:** the receipts and the credential history (every token issued and refused, every suspension, policy
  change and rotation), each openable as the stored document.

Two queries per read for the whole fleet (receipts and credential events, by principal_id over indexes), plus the
quota windows by _id. Writes nothing: suspend and restore go to the desk; "call now" goes to the fleet.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from services.answer.app import window_start
from sim.envelope import utc_iso

RECENT_MIN = 15
ROWS = 12


def _iso(ts) -> str | None:
    return utc_iso(ts) if isinstance(ts, datetime) else ts


def _receipt_row(r: dict) -> dict:
    auth = r.get("authorization") or {}
    return {"receipt_id": r["receipt_id"], "at": _iso(r.get("ts")), "product_id": r.get("product_id"),
            "product_name": r.get("product_name"), "environment": r.get("environment"), "interface": r.get("interface"),
            "tool": r.get("tool"), "decision": auth.get("decision"), "reasons": auth.get("reasons") or [],
            "http_status": (r.get("transport") or {}).get("http_status"), "trace_id": r.get("trace_id"),
            "token_id": r.get("token_id")}


def _event_row(e: dict) -> dict:
    return {"event_id": e["event_id"], "kind": e["kind"], "at": _iso(e.get("at")), "actor": e.get("actor"),
            "reason": e.get("reason"), "environment": e.get("environment"), "purpose": e.get("purpose"),
            "token_id": e.get("token_id"), "detail": e.get("detail")}


def agents_view(db, now: datetime, fleet: dict | None = None, only: str | None = None) -> dict:
    buyers = {b["buyer_id"]: b for b in db["buyers"].find({}, {"_id": 0})}
    agents = sorted((b for b in buyers.values() if b.get("kind") == "principal" and b.get("principal_type") == "agent"
                     and (only is None or b["buyer_id"] == only)),
                    key=lambda b: (not b.get("fleet"), b.get("application_id", ""), b["buyer_id"]))
    ids = [a["buyer_id"] for a in agents]
    since = now - timedelta(minutes=RECENT_MIN)
    receipts: dict[str, list] = {i: [] for i in ids}
    for r in db["receipts"].find({"principal_id": {"$in": ids}, "ts": {"$gte": since}}, {"_id": 0}).sort("ts", -1).limit(2000):
        receipts[r["principal_id"]].append(r)
    events: dict[str, list] = {i: [] for i in ids}
    for e in db["credential_events"].find({"principal_id": {"$in": ids}}, {"_id": 0}).sort("at", -1).limit(500):
        events[e["principal_id"]].append(e)
    apps = {a.get("application_id") for a in agents}
    grants = list(db["grants"].find({"application_id": {"$in": list(apps)}, "status": "active"}, {"_id": 0}))
    minute, day = utc_iso(window_start(now, "minute")), utc_iso(window_start(now, "day"))
    keys = [f"principal:{i}|minute|{minute}" for i in ids] + [f"{g['grant_id']}|day|{day}" for g in grants]
    used = {w["_id"]: w.get("n", 0) for w in db["quota_windows"].find({"_id": {"$in": keys}}, {"n": 1})}
    scripts = {a["principal_id"]: a for a in (fleet or {}).get("agents", [])}

    out = []
    for a in agents:
        pid, app = a["buyer_id"], buyers.get(a.get("application_id"), {})
        mine = receipts[pid]
        refused = [r for r in mine if (r.get("authorization") or {}).get("decision") == "DENY"]
        reasons: dict[str, int] = {}
        for r in refused:
            for x in (r.get("authorization") or {}).get("reasons") or ["?"]:
                reasons[x] = reasons.get(x, 0) + 1
        cred = next((e for e in events[pid] if e["kind"] in ("provisioned", "registered", "rotated")), None)
        script = scripts.get(pid) or {}
        rl = a.get("rate_limit")
        out.append({
            "principal_id": pid, "name": a.get("name"), "status": a.get("status"), "fleet": bool(a.get("fleet")),
            "registered": bool(a.get("registered")),
            "identity": {
                "application_id": app.get("buyer_id"), "application": app.get("name"),
                "organisation": buyers.get(a.get("organisation_id") or app.get("organisation_id"), {}).get("name"),
                "partner": buyers.get(app.get("partner_id"), {}).get("name"), "route": app.get("route"),
                "purposes": a.get("purposes") or [], "environments": a.get("environments") or [],
                "interface": script.get("interface"), "every_s": script.get("every_s"),
                "credential": {"kind": cred["kind"], "at": _iso(cred["at"]), "mode": (cred.get("detail") or {}).get("mode"),
                               "previous_valid_until": (cred.get("detail") or {}).get("previous_valid_until")} if cred else None,
            },
            "policy": {
                "allowed_products": a.get("allowed_products"),
                "rate_limit": rl, "rate_used": used.get(f"principal:{pid}|minute|{minute}", 0) if rl else None,
                "grants": [{"grant_id": g["grant_id"], "product_id": g["product_id"], "environment": g["environment"],
                            "limit": g["quota"]["limit"], "window": g["quota"]["window"],
                            "used": used.get(f"{g['grant_id']}|day|{day}", 0) if g["quota"]["window"] == "day" else None}
                           for g in grants if g["application_id"] == a.get("application_id")],
            },
            "observability": {
                "window_min": RECENT_MIN, "calls": len(mine), "answered": sum(1 for r in mine if r not in refused),
                "refused": len(refused), "reasons": reasons, "last_at": _iso(mine[0]["ts"]) if mine else None,
                "tools": script.get("tools") or [],
            },
            "recent": [_receipt_row(r) for r in mine[:ROWS]],
            "events": [_event_row(e) for e in events[pid][:ROWS]],
        })
    applications = [{"application_id": b["buyer_id"], "name": b.get("name"),
                     "organisation": buyers.get(b.get("organisation_id"), {}).get("name")}
                    for b in sorted(buyers.values(), key=lambda b: b["buyer_id"])
                    if b.get("kind") == "application" and b.get("status") == "active" and not b.get("internal")]
    return {"now": utc_iso(now), "agents": out, "applications": applications,
            "purposes": sorted({p for a in agents for p in a.get("purposes") or []}),
            "fleet": {k: (fleet or {}).get(k) for k in ("reachable", "url", "watching", "watch_s", "run")} if fleet is not None else None}


REASONS = ("SUSPENDED", "ENVIRONMENT", "PURPOSE", "ENTITLEMENT", "PRINCIPAL_SCOPE", "RATE_LIMIT", "QUOTA", "LEGAL_BASIS")
EVENT_KINDS = ("provisioned", "registered", "token_issued", "token_refused", "rotated", "suspended", "restored", "policy_changed")


def about(db, now: datetime, report: dict | None) -> dict:
    """The explainer page (/agents/about): live counts from the ledger, by IPOE pillar, and the last fleet check's
    report (a file the fleet check writes under `.demo/`), or None if none ran here. One count
    per figure, each over an index (principal_type, caller, the reasons' first entry, kind)."""
    agents = list(db["buyers"].find({"kind": "principal", "principal_type": "agent"},
                                    {"_id": 0, "buyer_id": 1, "application_id": 1, "organisation_id": 1, "status": 1, "fleet": 1}))
    day = now - timedelta(hours=24)
    calls = db["receipts"].count_documents({"caller": "agent", "ts": {"$gte": day}})
    refused = {r: db["receipts"].count_documents({"caller": "agent", "ts": {"$gte": day}, "authorization.reasons.0": r}) for r in REASONS}
    by_door = {d: db["receipts"].count_documents({"caller": "agent", "ts": {"$gte": day}, "interface": d}) for d in ("rest", "mcp")}
    events = {k: db["credential_events"].count_documents({"kind": k}) for k in EVENT_KINDS}
    return {
        "now": utc_iso(now),
        "identity": {"agents": len(agents), "applications": len({a.get("application_id") for a in agents}),
                     "organisations": len({a.get("organisation_id") for a in agents}),
                     "tokens_issued": events["token_issued"], "tokens_refused": events["token_refused"]},
        "policy": {"suspended": sum(1 for a in agents if a.get("status") == "suspended"),
                   "refused_24h": {k: v for k, v in refused.items() if v}},
        "observability": {"calls_24h": calls, "by_door_24h": by_door, "refused_24h": sum(refused.values())},
        "evidence": {"credential_events": {k: v for k, v in events.items() if v}},
        "fleet_check": report,
    }


def suspended_agents(db, application_id: str) -> list[dict]:
    """The Sandbox's note: the application's agents now suspended. The presenter
    keeps calling as itself; only the agent's own calls are refused."""
    return [{"principal_id": p["buyer_id"], "name": p.get("name")}
            for p in db["buyers"].find({"kind": "principal", "principal_type": "agent", "application_id": application_id,
                                        "status": "suspended"}, {"_id": 0, "buyer_id": 1, "name": 1})]
