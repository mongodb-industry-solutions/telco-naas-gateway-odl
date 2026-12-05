"""The simulated channel partner reads its usage: Lattice asks the operator's TMF635 door for the rated usage
of the applications it brings (contracts/tmf635/v5.0.0; the desk serves it, services/desk/tmf635.py).

Usage (from the repo root; the desk running, make desk or make dashboard):
  uv run python -m sim.partner_usage                          # every record, newest day first, as a table
  uv run python -m sim.partner_usage --since 2026-11-01       # usageDate.gte
  uv run python -m sim.partner_usage --json                   # the ProductUsage documents as answered

The partner names itself in X-Channel-Partner, as for its orders (sim/partner_order.py).
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request

from sim.partner_order import DESK_DEFAULT, PARTNER

BASE = "/tmf-api/productUsageManagement/v5"


def fetch(desk: str, params: dict, timeout_s: float = 15.0) -> tuple[int, object, dict]:
    query = urllib.parse.urlencode({k: v for k, v in params.items() if v})
    req = urllib.request.Request(f"{desk.rstrip('/')}{BASE}/productUsage{'?' + query if query else ''}",
                                 headers={"X-Channel-Partner": PARTNER})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as r:
            return r.status, json.loads(r.read() or b"null"), {k.lower(): v for k, v in r.headers.items()}
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null"), {k.lower(): v for k, v in e.headers.items()}


def row(u: dict) -> str:
    c = {x["name"]: x["value"] for x in u["usageCharacteristic"]}
    rated, *share = u["usageProductPrice"]
    money = rated["price"]["dutyFreeAmount"]
    cut = share[0]["price"]["dutyFreeAmount"]["value"] if share else "-"
    return (f"{c['usageDate']}  {c['application']:<28} {u['usageSpecification']['name']:<28} "
            f"{c['ratedCalls']:>6} rated  {money['value']:>9} {money['unit']}  share {cut}"
            f"{'' if c['dayComplete'] else '  (day still open)'}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sim.partner_usage", description=__doc__.splitlines()[0])
    parser.add_argument("--desk", default=DESK_DEFAULT)
    parser.add_argument("--since", help="usageDate.gte (YYYY-MM-DD)")
    parser.add_argument("--json", action="store_true", help="print the ProductUsage documents")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    status, out, headers = fetch(args.desk, {"usageDate.gte": args.since})
    print(f"HTTP {status}" + (f" · {headers.get('x-total-count')} usage records" if status == 200 else ""))
    if status != 200 or args.json:
        print(json.dumps(out, indent=2))
    else:
        for u in out:
            print(row(u))
    return 0 if status == 200 else 1


if __name__ == "__main__":
    sys.exit(main())
