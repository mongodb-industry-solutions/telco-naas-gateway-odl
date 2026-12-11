"""The Settlement page, read-only: who owes what, to whom, per product, for a period, from the usage rollups.

Every figure is a sum of `usage_rollups`, and every figure links to its receipts: `receipts()`
turns the same selection into a receipts query over the same windows (each day's own cut-off), so the list's count
is the figure. A live check compares them, figure by figure.

- **Five lines:** customer revenue (by partner, then application), internal chargeback (by cost
  centre), console calls and harness calls (simulated calls), the agent fleet. Kept apart.
- **Rated revenue** is the headline: the customer line plus the agent traffic line, rated amounts
  only. The lines stay apart below it.
- **The partner's share** is `settlement.share` on the partner's document in `buyers`: a configured parameter, said so.
- **Freshness:** answers by their disclosure (CURRENT, STALE: marked and still rated), and calls neither answered
  nor refused (e.g. refused for freshness, 503): never billed.
- **Demo data:** the ledger starts at the latest cold reset of the database: "Ledger since the reset of
  …", from its `resets` record. `GO_LIVE` (a date), when set, overrides it for the hosted deployment. Neither: every
  figure is demo data, said once.
"""

from __future__ import annotations

import os
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from services.metering.rollups import COLLECTION, day_start
from sim.envelope import utc_iso

PERIODS = {"today": "Today", "7d": "Last 7 days", "month": "This month"}
LINES = [
    ("customer", "Customer revenue", "Our customers' applications, direct or through a partner"),
    ("internal", "Internal chargeback", "The operator's own channels, charged to their cost centres"),
    ("console", "Console calls (tests, not billed)", "The presenter's Product call and the Studio's tests"),
    ("harness", "Harness calls (tests, not billed)", "The live checks"),
    ("fleet", "Agent traffic (rated)", "The agents on the Agents view"),
]
REVENUE_LINES = ("customer", "fleet")  # what the headline sums
ASSISTANT = {"identity": "agw-ledger-assistant",
             "says": "The operator's ledger assistant reads this ledger as agw-ledger-assistant: a read-only Atlas service "
                     "account, narrowed in its code to the gateway's ledger. It never calls the gateway, and it can't write."}
STALE_AFTER_S = 180  # metering rebuilds every 60 s
OUTCOMES = ("answered", "refused", "not_answered")


def days_of(period: str, now: datetime) -> list[str]:
    today = now.astimezone(timezone.utc).date()
    first = {"today": today, "7d": today - timedelta(days=6), "month": today.replace(day=1)}[period]
    return [(first + timedelta(days=i)).isoformat() for i in range((today - first).days + 1)]


def _money(amounts: dict) -> list[dict]:
    return [{"currency": c, "amount": float(round(a, 6))} for c, a in sorted(amounts.items()) if a]


def _add(amounts: dict, m: dict | None) -> None:
    if m and m.get("amount") is not None:
        amounts[m.get("currency") or "?"] += Decimal(repr(m["amount"]))


def _counts() -> dict:
    return {"calls": 0, "answered": 0, "refused": 0, "rated": defaultdict(Decimal), "rated_quantity": 0,
            "chargeback": defaultdict(Decimal), "chargeback_quantity": 0}


def _tally(c: dict, r: dict) -> None:
    c["calls"] += r["calls"]
    c["answered"] += r["answered"]
    c["refused"] += r["refused"]
    _add(c["rated"], r.get("rated"))
    _add(c["chargeback"], r.get("chargeback"))
    c["rated_quantity"] += (r.get("rated") or {}).get("quantity") or 0
    c["chargeback_quantity"] += (r.get("chargeback") or {}).get("quantity") or 0


def _out(c: dict) -> dict:
    return {**c, "not_answered": c["calls"] - c["answered"] - c["refused"], "rated": _money(c["rated"]),
            "chargeback": _money(c["chargeback"])}


def go_live() -> str | None:
    value = os.environ.get("GO_LIVE") or None
    if value:
        date.fromisoformat(value)  # a date, or the page fails loudly
    return value


def demo_data(db, live: str | None) -> tuple[str, str | None]:
    """The demo-data line, and the reset it names (an ISO time) when it names one."""
    if live:
        return f"Ledger data before {live} is demo data.", None
    last = db["resets"].find_one({"status": "ok"}, {"_id": 0, "at": 1}, sort=[("at", -1)])
    if last:
        at = last["at"] if last["at"].tzinfo else last["at"].replace(tzinfo=timezone.utc)
        return (f"Ledger since the reset of {at.day} {at:%b %Y, %H:%M} UTC: every figure here is demo data from the "
                f"runs since."), utc_iso(at)
    return "Go-live isn't set: every figure here is demo data. The ledger is reset clean at go-live.", None


def settlement(db, now: datetime, period: str = "today") -> dict:
    if period not in PERIODS:
        period = "today"
    days = days_of(period, now)
    rollups = one_run_per_day(db, days)
    buyers = {b["buyer_id"]: b for b in db["buyers"].find({}, {"_id": 0, "buyer_id": 1, "name": 1, "kind": 1,
                                                                 "settlement": 1, "cost_centre": 1})}
    names = {p["product_id"]: p.get("name") for p in db["products"].find({}, {"_id": 0, "product_id": 1, "name": 1})}

    lines = {k: _counts() for k, _, _ in LINES}
    partners: dict = defaultdict(lambda: {"apps": defaultdict(_counts), "total": _counts()})
    centres: dict = defaultdict(lambda: {"apps": defaultdict(_counts), "total": _counts()})
    products: dict = defaultdict(_counts)
    product_revenue: dict = defaultdict(lambda: defaultdict(Decimal))  # the customer line's, per product
    product_lines: dict = {}
    refusals: dict = defaultdict(int)
    freshness: dict = defaultdict(lambda: {"answered": 0, "rated": 0})
    for r in rollups:
        _tally(lines[r["line"]], r)
        _tally(products[r["product_id"] or "-"], r)
        product_lines[r["product_id"] or "-"] = r.get("product_line")
        if r["line"] == "customer":
            _add(product_revenue[r["product_id"] or "-"], r.get("rated"))
        for reason, n in (r.get("refusals") or {}).items():
            refusals[reason] += n
        for status, f in (r.get("freshness") or {}).items():
            freshness[status]["answered"] += f["answered"]
            freshness[status]["rated"] += f["rated"]
        if r["line"] == "customer":
            p = partners[r.get("partner_id")]
            _tally(p["apps"][r["application_id"] or "-"], r)
            _tally(p["total"], r)
        elif r["line"] == "internal":  # by the application's cost centre (buyers), charged or not (sandbox is free)
            c = centres[(buyers.get(r["application_id"]) or {}).get("cost_centre")]
            _tally(c["apps"][r["application_id"] or "-"], r)
            _tally(c["total"], r)

    def name(buyer_id):
        return (buyers.get(buyer_id) or {}).get("name") or buyer_id

    def partner_row(pid, p):
        total = _out(p["total"])
        share = ((buyers.get(pid) or {}).get("settlement") or {}).get("share") if pid else None
        row = {"partner_id": pid, "name": name(pid) if pid else "Direct", "total": total, "share": share,
               "applications": sorted(({"application_id": a, "name": name(a), **_out(c)} for a, c in p["apps"].items()),
                                      key=lambda x: (-x["calls"], x["application_id"]))}
        if share is not None:
            revenue = p["total"]["rated"]
            row["partner_amount"] = _money({c: a * Decimal(repr(share)) for c, a in revenue.items()})
            row["operator_amount"] = _money({c: a * (1 - Decimal(repr(share))) for c, a in revenue.items()})
        return row

    as_ofs = [r["rolled_up_as_of"] for r in rollups if not r.get("complete")] or [r["rolled_up_as_of"] for r in rollups]
    last_run = max((r["rolled_up_at"] for r in rollups), default=None)
    totals = _counts()
    for r in rollups:
        _tally(totals, r)
    live = go_live()
    line, reset_at = demo_data(db, live)
    revenue = _counts()
    for k in REVENUE_LINES:
        for currency, amount in lines[k]["rated"].items():
            revenue["rated"][currency] += amount
        revenue["rated_quantity"] += lines[k]["rated_quantity"]
    return {
        "period": {"id": period, "label": PERIODS[period], "first": days[0], "last": days[-1], "periods": PERIODS},
        "as_of": utc_iso(min(as_ofs)) if as_ofs else None,
        "metering_stale": last_run is None or (now - last_run).total_seconds() > STALE_AFTER_S,
        "go_live": live,
        "ledger_since": reset_at,
        "demo_data": line,
        "totals": _out(totals),
        "revenue": {"label": "Rated revenue", "lines": list(REVENUE_LINES), "rated": _money(revenue["rated"]),
                    "rated_quantity": revenue["rated_quantity"]},
        "lines": [{"line": k, "label": label, "what": what, **_out(lines[k])} for k, label, what in LINES],
        "partners": sorted((partner_row(pid, p) for pid, p in partners.items()),
                           key=lambda x: (x["partner_id"] is None, x["name"])),
        "cost_centres": sorted(({"cost_centre": cc, **_out(c["total"]),
                                 "applications": [{"application_id": a, "name": name(a), **_out(x)} for a, x in c["apps"].items()]}
                                for cc, c in centres.items()), key=lambda x: x["cost_centre"] or ""),
        "products": sorted(({"product_id": pid, "name": names.get(pid), "product_line": product_lines.get(pid),
                             **_out(c), "customer_rated": _money(product_revenue[pid])} for pid, c in products.items()),
                           key=lambda x: (-x["calls"], x["product_id"])),
        "freshness": {"by_status": {s: freshness[s] for s in sorted(freshness)},
                      "not_answered": _out(totals)["not_answered"]},
        "refusals": [{"reason": k, "n": v} for k, v in sorted(refusals.items(), key=lambda kv: (-kv[1], kv[0]))],
        "rollups": len(rollups),
        "cut": cut_of(rollups),
        "sample_rollup": max(rollups, key=lambda r: (r["rolled_up_at"], r["calls"]))["_id"] if rollups else None,
        "assistant": ASSISTANT,
    }


def one_run_per_day(db, days: list[str], tries: int = 4) -> list[dict]:
    """The period's rollups, each day's from a single metering run (read again if a rebuild was caught half-way)."""
    for _ in range(tries):
        rollups = list(db[COLLECTION].find({"day": {"$in": days}}))
        runs: dict = defaultdict(set)
        for r in rollups:
            runs[r["day"]].add(r["rolled_up_at"])
        if all(len(v) == 1 for v in runs.values()):
            break
        time.sleep(1)
    return rollups


def cut_of(rollups: list[dict]) -> str:
    """The cut-offs the figures were counted to, for the days still open ('day@iso,…'): a figure's link carries them,
    so its receipts are counted to the same cut-off even after metering has rebuilt the day."""
    open_days = {r["day"]: r["rolled_up_as_of"] for r in rollups if not r.get("complete")}
    return ",".join(f"{d}@{utc_iso(t)}" for d, t in sorted(open_days.items()))


# --- every figure's receipts ---------------------------------------------------------------------------------------

LINE_FILTERS = {
    "fleet": {"traffic": "fleet"},
    "console": {"traffic": {"$ne": "fleet"}, "caller": "console"},
    "harness": {"traffic": {"$ne": "fleet"}, "caller": "harness"},
    "internal": {"traffic": {"$ne": "fleet"}, "caller": {"$nin": ["console", "harness"]}, "route": "internal"},
    "customer": {"traffic": {"$ne": "fleet"}, "caller": {"$nin": ["console", "harness"]}, "route": {"$ne": "internal"}},
}
REVENUE_FILTER = {"$or": [LINE_FILTERS[k] for k in REVENUE_LINES]}  # the headline's selection: `line=revenue`
SELECTORS = ("line", "partner", "application", "product", "reason", "rating", "data_status", "outcome", "cost_centre",
             "cut")
DIRECT = "direct"  # the partner selector for applications with no partner


def parse_cut(cut: str | None) -> dict[str, datetime]:
    out = {}
    for part in (cut or "").split(","):
        day, _, iso = part.partition("@")
        if day and iso:
            out[day] = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return out


def windows(db, days: list[str], cut: dict[str, datetime] | None = None) -> list[dict]:
    """Each day's receipts window, to the cut-off its figures were counted to: the link's (`cut`) for a day still open
    when the page was read, else the day's stored one."""
    out = []
    for day in days:
        as_of = (cut or {}).get(day)
        if as_of is None:
            r = db[COLLECTION].find_one({"day": day}, {"rolled_up_as_of": 1}, sort=[("rolled_up_at", -1)])
            as_of = r and r["rolled_up_as_of"]
        if as_of:
            out.append({"ts": {"$gte": day_start(day), "$lt": min(day_start(day) + timedelta(days=1), as_of)}})
    return out


def receipt_filter(db, now: datetime, period: str, sel: dict) -> dict | None:
    days = days_of(period if period in PERIODS else "today", now)
    w = windows(db, days, parse_cut(sel.get("cut")))
    if not w:
        return None
    f: dict = {"$and": [{"$or": w}]}
    if sel.get("line") == "revenue":
        f["$and"].append(REVENUE_FILTER)
    elif sel.get("line") in LINE_FILTERS:
        f["$and"].append(LINE_FILTERS[sel["line"]])
    if sel.get("partner"):
        f["partner_id"] = None if sel["partner"] == DIRECT else sel["partner"]
    for key, field in (("application", "application_id"), ("product", "product_id"), ("rating", "rating.state"),
                       ("cost_centre", "rating.cost_centre")):
        if sel.get(key):
            f[field] = sel[key]
    if sel.get("reason"):
        f["authorization.decision"], f["authorization.reasons"] = "DENY", sel["reason"]
    if sel.get("data_status"):
        f["result.state"], f["result.data_status"] = "EXECUTED", sel["data_status"]
    outcome = sel.get("outcome")
    if outcome == "answered":
        f["result.state"] = "EXECUTED"
    elif outcome == "refused":
        f["authorization.decision"] = "DENY"
    elif outcome == "not_answered":
        f["$and"].append({"result.state": {"$ne": "EXECUTED"}, "authorization.decision": {"$ne": "DENY"}})
    return f


def receipts(db, now: datetime, period: str, sel: dict, limit: int = 50) -> dict:
    f = receipt_filter(db, now, period, sel)
    if f is None:
        return {"count": 0, "receipts": [], "selection": sel, "period": period}
    rows = []
    for r in db["receipts"].find(f, {"_id": 0}).sort("ts", -1).limit(limit):
        auth, rating = r.get("authorization") or {}, r.get("rating") or {}
        rows.append({"receipt_id": r["receipt_id"], "at": utc_iso(r["ts"]) if isinstance(r.get("ts"), datetime) else r.get("ts"),
                     "kind": r.get("kind"), "environment": r.get("environment"), "application_id": r.get("application_id"),
                     "product_id": r.get("product_id"), "caller": r.get("caller"), "decision": auth.get("decision"),
                     "reasons": auth.get("reasons") or [], "rating": rating.get("state"), "amount": rating.get("amount"),
                     "currency": rating.get("currency"), "data_status": (r.get("result") or {}).get("data_status")})
    return {"count": db["receipts"].count_documents(f), "receipts": rows, "selection": sel, "period": period,
            "periods": PERIODS}
