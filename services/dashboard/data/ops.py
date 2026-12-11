"""Read-only data layer for the dashboard. Every function returns plain JSON-able dicts.

Separable on purpose: the presentation is the Next.js front end (frontend/), which reads these
functions' results through the backend's /api/* routes. Nothing here
writes: only find, aggregate, count, collStats/listCollections/getClusterParameter and the workspace's
listStreamProcessors/getStreamProcessorStats. a test checks that statically, and the
live check records every command sent and fails on any write.

The lag aggregations live in `queries/*.json`, plain MQL (Extended JSON dates, {{placeholder}} tokens),
so an operator's own monitoring (e.g. a Grafana panel on the MongoDB data source) could reuse them.
"""

from __future__ import annotations

import math
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from bson import json_util

from ingest.asp import load_pipeline, pipeline_sha256, pipeline_values, with_credentials
from ingest.deploy import DEPLOYMENTS_COLL, DLQ_COLL, PROCESSOR, SOURCE_DIR
from services.lag_observer.observer import NAME as OBSERVER, OBSERVATIONS, OFFSETS
from sim.estate import COLLECTION, status as estate_status
from sim.identity import NARRATIVE_SUBSCRIBER, msisdn, subscriber_id

QUERIES = Path(__file__).resolve().parent.parent / "queries"
COLD_GAP_S = 300  # a cold point = first observation after >= 5 min without one (stated proxy for ingest idle)
RANGES = {"1h": (timedelta(hours=1), "minute", 1), "24h": (timedelta(hours=24), "minute", 15), "7d": (timedelta(days=7), "hour", 2)}
BIN_MS = {"minute": 60_000, "hour": 3_600_000}
WORKSPACE_REFRESH_S = 15


def iso(ts: datetime | None) -> str | None:
    if ts is None:
        return None
    ts = ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def nearest_rank(values: list[float], p: float) -> float | None:
    """Nearest rank, the same definition as the queries' $arrayElemAt."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(1, math.ceil(p * len(ordered))) - 1]


def render_query(name: str, values: dict) -> list:
    text = (QUERIES / name).read_text(encoding="utf-8")
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", str(value))
    if "{{" in text:
        raise ValueError(f"unrendered placeholder in {name}")
    return json_util.loads(text)


def lag(db, range_key: str = "24h", now: datetime | None = None) -> dict:
    span, bin_unit, bin_size = RANGES[range_key]
    now = now or datetime.now(timezone.utc)
    since = now - span
    values = {"since": iso(since), "lookback_since": iso(since - timedelta(seconds=COLD_GAP_S)),
              "cold_gap_s": COLD_GAP_S, "bin_unit": bin_unit, "bin_size": bin_size}
    points = list(db[OBSERVATIONS].aggregate(render_query("lag_points.json", values)))
    buckets = list(db[OBSERVATIONS].aggregate(render_query("lag_buckets.json", values)))
    steady = [p for p in points if not p["cold"] and not p["late"] and not p["induced_downtime"]]
    commit = [p["commit_lag_ms"] for p in steady]
    merge = [p["merge_lag_ms"] for p in steady if p["merge_lag_ms"] is not None]
    colds = [p for p in points if p["cold"]]
    return {
        "range": range_key,
        "bin": f"{bin_size} {bin_unit}",
        "bin_ms": bin_size * BIN_MS[bin_unit],  # the chart breaks its lines where buckets are not adjacent
        "since": iso(since),
        "points": [{**p, "event_time": iso(p["event_time"]), "wall_time": iso(p["wall_time"])} for p in points],
        "buckets": [{**b, "bucket": iso(b["bucket"])} for b in buckets],
        "headline": {
            "n": len(points),
            "steady_n": len(steady),
            "commit_p50": nearest_rank(commit, 0.50),
            "commit_p95": nearest_rank(commit, 0.95),
            "merge_p50": nearest_rank(merge, 0.50),
            "merge_p95": nearest_rank(merge, 0.95),
            "latest_cold": ({"commit_lag_ms": colds[-1]["commit_lag_ms"], "wall_time": iso(colds[-1]["wall_time"])} if colds else None),
            "late": sum(1 for p in points if p["late"]),
            "induced_downtime": sum(1 for p in points if p["induced_downtime"]),
            "source_clock_ahead": sum(1 for p in points if p["source_clock_ahead"]),
        },
        "cold_gap_s": COLD_GAP_S,
    }


def _dlq_row(d: dict) -> dict:
    source = (d.get("_stream_meta") or {}).get("source") or {}
    doc = dict(d.get("doc") or {})
    check = doc.pop("_check", None)
    doc.pop("_fact_record", None)
    return {
        "id": str(d.get("_id")),
        "dlq_time": iso(d.get("dlqTime")),
        "check": check,
        "reason": (d.get("errInfo") or {}).get("reason"),
        "operator": d.get("operatorName"),
        "topic": source.get("topic"), "partition": source.get("partition"), "offset": source.get("offset"),
        "event_id": doc.get("event_id"),
        "schema_version": doc.get("schema_version"),
        "envelope": json_util.dumps(doc, indent=2, json_options=json_util.RELAXED_JSON_OPTIONS),
    }


def dlq(db, limit: int = 20) -> dict:
    by_check = list(db[DLQ_COLL].aggregate(render_query("dlq_by_check.json", {})))
    recent = [_dlq_row(d) for d in db[DLQ_COLL].find({}, sort=[("dlqTime", -1)], limit=limit)]
    return {"by_check": [{**b, "latest": iso(b.get("latest"))} for b in by_check], "total": sum(b["n"] for b in by_check), "recent": recent}


def dlq_entry(db, entry_id: str) -> dict | None:
    """One DLQ document for the selected-row panel (no inline expansion)."""
    from bson import ObjectId
    from bson.errors import InvalidId

    try:
        d = db[DLQ_COLL].find_one({"_id": ObjectId(entry_id)})
    except InvalidId:
        return None
    return _dlq_row(d) if d else None


def narrative(db, n: int = NARRATIVE_SUBSCRIBER) -> dict:
    sid = subscriber_id(n)
    doc = db[COLLECTION].find_one({"_id": sid}) or {}
    as_of = (doc.get("as_of") or {}).get("sim_changes")
    merge_time = (doc.get("merge_time") or {}).get("sim_changes")
    return {
        "subscriber_id": sid,
        "number": msisdn(n),
        "msisdn_hash": (doc.get("identifiers") or {}).get("msisdn_hash"),
        "current_iccid_hash": (doc.get("identifiers") or {}).get("current_iccid_hash"),
        "sim_changes": [
            {"ts": iso(c["ts"]), "channel": c.get("channel"), "via": c.get("via"), "event_id": c.get("event_id")}
            for c in reversed(doc.get("sim_changes", []))
        ],
        "as_of": iso(as_of),
        "merge_time": iso(merge_time),
        "source_lag_ms": round((merge_time - as_of).total_seconds() * 1000) if as_of and merge_time else None,
        "legal_basis": [
            {"purpose": purpose, **{k: (iso(v) if isinstance(v, datetime) else v) for k, v in basis.items()}}
            for purpose, basis in (doc.get("legal_basis") or {}).items()
        ],
    }


_workspace: dict = {"at": 0.0, "value": None}


def workspace_client(appname: str = "agent-gateway-demo/dashboard"):
    """A client on the stream processing workspace with MONGODB_URI_READONLY's credentials."""
    from pymongo import MongoClient

    uri = with_credentials(os.environ["ASP_WORKSPACE_URI"], os.environ["MONGODB_URI_READONLY"])
    return MongoClient(uri, serverSelectionTimeoutMS=8000, appname=appname)


def workspace_processors(force: bool = False, client=None) -> dict:
    """Every processor in the stream processing workspace, with its stats, fetched at most every 15 s.

    Returns {"error": str | None, "processors": {name: {...}}}. Reads only (listStreamProcessors,
    getStreamProcessorStats) with MONGODB_URI_READONLY's credentials; a failure is shown, not raised. `client`
    reuses an open workspace connection (the answer service refreshes every 1.5 s); without it, one per call.
    """
    if not force and _workspace["value"] is not None and time.monotonic() - _workspace["at"] < WORKSPACE_REFRESH_S:
        return _workspace["value"]
    value: dict = {"error": None, "processors": {}}
    try:
        admin = (client or workspace_client()).admin
        for proc in admin.command({"listStreamProcessors": 1})["streamProcessors"]:
            name = proc["name"]
            entry = {"exists": True, "state": proc.get("state"), "tier": proc.get("tier")}
            s = admin.command({"getStreamProcessorStats": name, "options": {"verbose": True}}).get("stats", {})
            entry.update({k: s.get(k) for k in ("inputMessageCount", "outputMessageCount", "dlqMessageCount", "kafkaTotalOffsetLag")})
            entry["last_checkpoint"] = iso((s.get("lastCheckpoint") or {}).get("commitTime"))
            entry["last_message_in"] = iso(s.get("lastMessageIn"))
            value["processors"][name] = entry
    except Exception as e:  # the page shows the failure instead of failing
        value = {"error": f"{type(e).__name__}: {str(e)[:120]}", "processors": {}}
    _workspace.update(at=time.monotonic(), value=value)
    return value


def workspace_stats(processor: str = PROCESSOR, force: bool = False) -> dict:
    """One processor's state and stats (the /ops status strip)."""
    ws = workspace_processors(force)
    if ws["error"]:
        return {"exists": None, "error": ws["error"]}
    return ws["processors"].get(processor, {"exists": False, "state": None, "tier": None})


def status(db, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    deployed = db[DEPLOYMENTS_COLL].find_one({"processor": PROCESSOR}, sort=[("deployed_at", -1)]) or {}
    repo_sha = pipeline_sha256(load_pipeline(SOURCE_DIR, pipeline_values(db)))  # windows from the catalog
    offset = db[OFFSETS].find_one({"_id": OBSERVER}) or {}
    estate = estate_status(db[COLLECTION])
    observer_at = offset.get("updated_at")
    return {
        "processor": PROCESSOR,
        "workspace": workspace_stats(),
        "deployed_sha": (deployed.get("pipeline_sha256") or "")[:12] or None,
        "deployed_commit": deployed.get("git_commit"),
        "deployed_at": iso(deployed.get("deployed_at")),
        "repo_sha": repo_sha[:12],
        "matches_repo": deployed.get("pipeline_sha256") == repo_sha,
        "observer_updated_at": iso(observer_at),
        "observer_idle_s": round((now - observer_at).total_seconds()) if observer_at else None,
        "seeded": estate["count"],
        "pre_images": estate["pre_images"],
        "oplog_window_h": estate["oplog_window_h"],
        "preimages_kb": estate["preimages_kb"],
    }
