"""Usage rollups: a rebuildable view of the receipts, built where the data lives.

One document per day × environment × application × product × kind × line, with the grant. Built by one aggregation:
the receipts of a day up to the cut-off, grouped twice (first by key and outcome, a handful of buckets per key; then
by key, folding the buckets into counts and money), then `$merge`d into `usage_rollups`. Receipts are never touched.

Two writers can run at once (the dev console and the demo worktree both start metering, on the same database), so a
rebuild replaces a document only with a newer one, and removes only documents older than its own run: the newest
run's view wins whichever order they land in.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

COLLECTION = "usage_rollups"
LAG_S = 60  # the cut-off trails the run: a receipt's ts is its call's start, and it is written when the call ends
INTERVAL_S = 60
LINES = ("fleet", "console", "harness", "internal", "customer")  # first match wins
# Attributes of a key, not part of it: the largest non-null value ($max skips nulls), so the result doesn't depend on
# the receipts' order (older receipts lack product_line).
ATTRIBUTES = ("organisation_id", "partner_id", "route", "product_line")


def day_start(day: str) -> datetime:
    return datetime.combine(date.fromisoformat(day), time(), tzinfo=timezone.utc)


def day_of(ts: datetime) -> str:
    return ts.astimezone(timezone.utc).date().isoformat()


def cut_off(now: datetime) -> datetime:
    return (now - timedelta(seconds=LAG_S)).replace(microsecond=0)


def _sum_of(buckets: str, cond: dict | None, value: str = "$$b.n") -> dict:
    items = {"$filter": {"input": buckets, "as": "b", "cond": cond}} if cond else buckets
    return {"$sum": {"$map": {"input": items, "as": "b", "in": value}}}


def _by_key(buckets: str, field: str, value: dict) -> dict:
    """{k: value(k)} for each distinct, non-null bucket field k; `value` sees the key as $$k."""
    keys = {"$setDifference": [{"$map": {"input": buckets, "as": "b", "in": f"$$b.{field}"}}, [None]]}
    return {"$arrayToObject": {"$map": {"input": keys, "as": "k", "in": {"k": "$$k", "v": value}}}}


def _money(buckets: str, state: str, with_cost_centre: bool) -> dict:
    priced = {"$filter": {"input": buckets, "as": "b", "cond": {"$eq": ["$$b.rs", state]}}}
    money = {"quantity": _sum_of(priced, None, "$$b.q"),
             "amount": {"$toDouble": {"$round": [_sum_of(priced, None, "$$b.amt"), 6]}},
             "currency": {"$first": {"$setDifference": [{"$map": {"input": priced, "as": "b", "in": "$$b.cur"}}, [None]]}}}
    if with_cost_centre:
        money["cost_centre"] = {"$first": {"$setDifference": [{"$map": {"input": priced, "as": "b", "in": "$$b.cc"}}, [None]]}}
    return {"$cond": [{"$gt": [{"$size": priced}, 0]}, money, None]}


def pipeline(day: str, end: datetime, as_of: datetime, run_at: datetime) -> list[dict]:
    """The day's receipts with ts in [day start, end) → one rollup per key, merged into usage_rollups."""
    key = ("environment", "application_id", "product_id", "kind", "line", "grant_id")
    outcome = ("rs", "res", "dec", "reasons", "ds", "cur", "cc")
    complete = as_of >= day_start(day) + timedelta(days=1)
    return [
        {"$match": {"ts": {"$gte": day_start(day), "$lt": end}}},
        {"$project": {
            "_id": 0, "ts": 1, "environment": 1, "kind": 1,
            **{f: {"$ifNull": [f"${f}", None]} for f in ("application_id", "product_id", "grant_id", *ATTRIBUTES)},
            "line": {"$switch": {"branches": [
                {"case": {"$eq": ["$traffic", "fleet"]}, "then": "fleet"},
                {"case": {"$eq": ["$caller", "console"]}, "then": "console"},
                {"case": {"$eq": ["$caller", "harness"]}, "then": "harness"},
                {"case": {"$eq": ["$route", "internal"]}, "then": "internal"}], "default": "customer"}},
            "rs": {"$ifNull": ["$rating.state", "UNRATED"]},
            "res": {"$ifNull": ["$result.state", None]},
            "dec": {"$ifNull": ["$authorization.decision", None]},
            "reasons": {"$ifNull": ["$authorization.reasons", []]},
            "ds": {"$ifNull": ["$result.data_status", None]},
            "q": "$rating.quantity", "amt": {"$toDecimal": "$rating.amount"},
            "cur": {"$ifNull": ["$rating.currency", None]}, "cc": {"$ifNull": ["$rating.cost_centre", None]}}},
        {"$group": {
            "_id": {**{f: f"${f}" for f in key}, **{f: f"${f}" for f in outcome}},
            "n": {"$sum": 1}, "q": {"$sum": "$q"}, "amt": {"$sum": "$amt"},
            "first": {"$min": "$ts"}, "last": {"$max": "$ts"},
            **{f: {"$max": f"${f}"} for f in ATTRIBUTES}}},
        {"$group": {
            "_id": {f: f"$_id.{f}" for f in key},
            "buckets": {"$push": {**{f: f"$_id.{f}" for f in outcome}, "n": "$n", "q": "$q", "amt": "$amt"}},
            "calls": {"$sum": "$n"}, "first_ts": {"$min": "$first"}, "last_ts": {"$max": "$last"},
            **{f: {"$max": f"${f}"} for f in ATTRIBUTES}}},
        {"$addFields": {
            "deny": {"$filter": {"input": "$buckets", "as": "b", "cond": {"$eq": ["$$b.dec", "DENY"]}}},
            "answers": {"$filter": {"input": "$buckets", "as": "b",
                                    "cond": {"$and": [{"$eq": ["$$b.res", "EXECUTED"]}, {"$ne": ["$$b.ds", None]}]}}}}},
        {"$project": {
            "_id": {"$concat": [day, *(x for f in key for x in ("|", {"$ifNull": [f"$_id.{f}", "-"]}))]},
            "day": {"$literal": day},
            **{f: f"$_id.{f}" for f in key},
            **{f: 1 for f in ATTRIBUTES},
            "calls": 1,
            "answered": _sum_of("$buckets", {"$eq": ["$$b.res", "EXECUTED"]}),
            "refused": _sum_of("$deny", None),
            "refusals": {"$arrayToObject": {"$map": {
                "input": {"$reduce": {"input": "$deny", "initialValue": [], "in": {"$setUnion": ["$$value", "$$this.reasons"]}}},
                "as": "r", "in": {"k": "$$r", "v": _sum_of("$deny", {"$in": ["$$r", "$$b.reasons"]})}}}},
            "rating": _by_key("$buckets", "rs", _sum_of("$buckets", {"$eq": ["$$b.rs", "$$k"]})),
            "freshness": _by_key("$answers", "ds", {
                "answered": _sum_of("$answers", {"$eq": ["$$b.ds", "$$k"]}),
                "rated": _sum_of("$answers", {"$and": [{"$eq": ["$$b.ds", "$$k"]}, {"$eq": ["$$b.rs", "RATED"]}]})}),
            "rated": _money("$buckets", "RATED", with_cost_centre=False),
            "chargeback": _money("$buckets", "INTERNAL_CHARGEBACK", with_cost_centre=True),
            "first_ts": 1, "last_ts": 1,
            "rolled_up_as_of": {"$literal": as_of}, "rolled_up_at": {"$literal": run_at},
            "complete": {"$literal": complete}}},
        {"$merge": {"into": COLLECTION, "on": "_id", "whenNotMatched": "insert", "whenMatched": [
            {"$replaceWith": {"$cond": [{"$gte": ["$$new.rolled_up_at", "$rolled_up_at"]}, "$$new", "$$ROOT"]}}]}},
    ]


def ensure_indexes(db) -> None:
    db.receipts.create_index([("ts", 1)], name="ts")  # the rollup's window; the Settlement page's periods
    db[COLLECTION].create_index([("day", 1), ("rolled_up_at", 1)], name="day_rolled_up_at")


def rebuild(db, day: str, now: datetime) -> dict:
    """Rebuild one day at the cut-off now − LAG_S. Idempotent: run twice, the same documents (newer run times)."""
    as_of = cut_off(now)
    end = min(day_start(day) + timedelta(days=1), as_of)
    if end <= day_start(day):
        return {"day": day, "rollups": 0, "as_of": as_of, "skipped": "the day hasn't started before the cut-off"}
    run_at = now.astimezone(timezone.utc)
    db.receipts.aggregate(pipeline(day, end, as_of, run_at))
    removed = db[COLLECTION].delete_many({"day": day, "rolled_up_at": {"$lt": run_at}}).deleted_count  # keys gone
    rollups = db[COLLECTION].count_documents({"day": day, "rolled_up_at": run_at})
    return {"day": day, "rollups": rollups, "removed": removed, "as_of": as_of, "run_at": run_at}


def recent_days(now: datetime) -> list[str]:
    today = now.astimezone(timezone.utc).date()
    return [(today - timedelta(days=1)).isoformat(), today.isoformat()]


def ledger_days(db) -> list[str]:
    """Every UTC day that holds a receipt."""
    rows = db.receipts.aggregate([{"$group": {"_id": {"$dateToString": {"format": "%Y-%m-%d", "date": "$ts"}}}}])
    return sorted(r["_id"] for r in rows if r["_id"])


def missing_days(db) -> list[str]:
    have = set(db[COLLECTION].distinct("day"))
    return [d for d in ledger_days(db) if d not in have]
