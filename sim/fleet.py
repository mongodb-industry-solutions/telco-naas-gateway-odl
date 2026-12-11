"""The scripted agent fleet: six agents, each its own principal, calling the gateway as an agent
does, with its own secret and its own short-lived token, over MCP or REST.

Usage (from the repo root):
  uv run python -m sim.fleet                      (:8680; `make dashboard` starts it)
  uv run python -m sim.fleet --port 8680 --answer http://127.0.0.1:8700

Scripted callers, not LLM agents: each has a script (its products in order of preference, its
environment, its interface and its cadence), and nothing else. An MCP agent discovers its tools (`tools/list`, again
every TOOLS_REFRESH_S) and keeps calling the tool it knows, as an agent does: so when the operator suspends it, its
next call is refused with a receipt (DENY [SUSPENDED]), and when the Studio promotes a product line it is allowed,
the next discovery finds it (the Cedar protection agent and Roaming Status, once its production grant is made). REST
agents call SIM Swap's check.

**Where the agents live:** the customer applications have their agents, so a ledger is never empty: Northstar's
fraud sentinel and batch re-screen job in the Fraud Prevention App, the payments guard in Payments Authorisation,
Meridian's screening agent and Cedar's protection agent in their applications, the till QoS agent in Alpenmarkt's store
connectivity. The banks' agents call in production, where their products are live and rated; the batch job and the till
QoS agent in sandbox. Paces are realistic (`every_s`: banks often, stores rarely) and a run's calls are shared out by
`share`.

**Ambient traffic only while watched:** the agents call on their cadence only while someone has read GET /fleet in
the last WATCH_S seconds (the console's Agents view polls it), so an idle console writes no receipts.
`POST /agents/{id}/call` makes one call now, whatever the watch, and returns it whole: the request (the token named,
never shown), the response, the round trip and the gateway's own time (Server-Timing, or the MCP result's _meta).

Every call carries a W3C traceparent; the log keeps its trace id, so a receipt (`trace_id`) is matched to the call
that made it. The fleet writes nothing itself: the answer service writes the receipts.

**A run:** `POST /fleet/run {seconds, rate}` (the console's "Run the fleet"): the agents at about `rate` calls a second in all, each as
itself, while the rogue (`agent-ns-batch-rescreen`) works through its script: a product outside its allow-list, a token
for another purpose (refused at the token endpoint), a product of another purpose, the production endpoint with its
sandbox token, a burst past its own rate limit; then it keeps calling, so the operator's suspension shows on its next
call. Ambient calls pause while a run lasts. The run's every call is journalled (trace id, outcome, timings).
Secrets: `.demo/agents.json` (written by `scripts/agents.py provision`).
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import os
import sys
import time
import uuid
from collections import Counter, deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

PORT = 8680
WATCH_S = 30.0
TOOLS_REFRESH_S = 10.0
LOG = 50
FRAUD, SERVICE = "dpv:FraudPreventionAndDetection", "dpv:ServiceProvision"
REST_PATHS = {"sim-swap": "sim-swap/v2/check", "fiber-availability": "fiber-availability/v0/check"}
ROGUE = "agent-ns-batch-rescreen"
RUN_MAX_S, RATE_MAX = 120, 100.0
ORDERS_TTL_S = 30.0
SIMULATE_SPEEDUP = 10.0  # "Simulate requests": one application's agents at ten times their own pace
# Alpenmarkt's tills (the synthetic numbers 901-905, 908, 909; 906 is the stranger's) by site: seed/sites.json holds their hashes
TILLS = {"alpen-muc-marienplatz": (901, 902, 903), "alpen-muc-schwabing": (904,), "alpen-muc-pasing": (908, 909),
         "alpen-ham-altona": (905,)}


def rest_path(product: str) -> str:
    return next(path for prefix, path in REST_PATHS.items() if product.startswith(prefix))


@dataclass(frozen=True)
class Script:
    principal: str
    application: str
    purpose: str
    interface: str            # mcp | rest
    environment: str
    every_s: float
    prefer: tuple[str, ...]   # product ids (REST: the first) or tool-name prefixes (MCP), in order of preference
    numbers: tuple[int, ...] = (1, 2, 3, 6, 7, 8)
    share: float = 1.0                        # its weight when a run shares out the calls (Fleet.burst)
    sometimes: tuple[int, str] | None = None  # (every nth call, the product it asks for over REST, though it holds no grant)
    tills: bool = False                       # asks for a till of a store with an active order (its site orders, read each cycle)


FLEET = (
    Script("agent-ns-fraud-sentinel", "app-northstar-fraud", FRAUD, "rest", "production", 1.0, ("sim-swap-standard",), share=100),
    Script("agent-ns-payments-guard", "app-northstar-payments", FRAUD, "mcp", "production", 1.5, ("sim-swap-premium__check",), share=67),
    Script("agent-ns-batch-rescreen", "app-northstar-fraud", FRAUD, "rest", "sandbox", 6.0, ("sim-swap-standard",)),
    Script("agent-mer-screening", "app-meridian-fraud", FRAUD, "mcp", "production", 2.0, ("sim-swap-standard__check",),
           share=50, sometimes=(10, "sim-swap-premium")),
    Script("agent-cedar-protection", "app-cedar-fraud", FRAUD, "mcp", "production", 3.0,
           ("roaming-status-standard__retrieve", "roaming-status-premium__retrieve", "sim-swap-standard__check"), share=33),
    Script("agent-alpen-till-qos", "app-alpenmarkt-stores", SERVICE, "mcp", "sandbox", 20.0, ("qos-profiles__retrieve",), share=3, tills=True),
)
BY_ID = {s.principal: s for s in FLEET}


def simulate_rate(scripts) -> float:
    """The calls a second for one application's agents in "Simulate requests": each at SIMULATE_SPEEDUP times its own
    pace (`every_s`), the rogue's script apart (it keeps its own); never above RATE_MAX, and never below the one call a
    second the run route accepts (Alpenmarkt's till agent, at 20 s, would be 0.5 a second: it was refused)."""
    return max(1.0, min(RATE_MAX, round(sum(SIMULATE_SPEEDUP / s.every_s for s in scripts if s.principal != ROGUE), 2)))


def body_for(target: str, n: int) -> dict:
    """The request an agent sends: a number for SIM Swap, a device for Roaming Status or QoS Profiles, an address for fiber."""
    from sim.fiber_locations import SCRIPT as LOCATIONS
    from sim.identity import msisdn

    if target.startswith("fiber-availability"):
        loc = LOCATIONS[n % len(LOCATIONS)]
        return {"location": {"lat": loc.lat, "lng": loc.lng}}
    if target.startswith(("roaming-status", "qos-profiles")):
        return {"device": {"phoneNumber": msisdn(n)}}
    return {"phoneNumber": msisdn(n)}


def server_timing(value: str | None) -> dict:
    """{step: ms} from a Server-Timing header (services/answer/timing.py): identity, grant, quota, receipt, gateway."""
    out = {}
    for part in (value or "").split(","):
        name, _, rest = part.strip().partition(";")
        if rest.startswith("dur="):
            with contextlib.suppress(ValueError):
                out[name] = float(rest[4:])
    return out


class Agent:
    def __init__(self, script: Script, answer_url: str | list[str], tokens=None):
        from services.answer.tokens import TokenClient

        # one URL, or the gateway's replicas, taken in turn call by call: the gateway keeps no
        # state of its own (identity, quotas and receipts are in MongoDB), so any replica answers any call
        self.script = script
        self.urls = [u.rstrip("/") for u in ([answer_url] if isinstance(answer_url, str) else answer_url)]
        self.tokens = tokens or TokenClient(script.principal, lambda: self.answer_url)
        self.log: deque[dict] = deque(maxlen=LOG)
        self.counts: Counter = Counter()
        self.tools: list[str] = []
        self.tools_at = 0.0
        self.n = 0
        self.next_at = 0.0
        self.busy = False
        self.journal: list | None = None  # a run's every call (Fleet.burst)
        self.open_tills: list[int] = []   # the till QoS agent: the tills of the stores it last found open
        self.orders_at = float("-inf")

    @property
    def answer_url(self) -> str:
        return self.urls[self.n % len(self.urls)]

    def summary(self) -> dict:
        s = self.script
        return {"principal_id": s.principal, "application_id": s.application, "interface": s.interface,
                "environment": s.environment, "purpose": s.purpose, "every_s": s.every_s, "tools": self.tools,
                "calls": sum(self.counts.values()), "outcomes": dict(self.counts), "recent": list(self.log)[-10:][::-1]}

    async def call(self, product: str | None = None, purpose: str | None = None, x_environment: str | None = None,
                   step: str | None = None) -> dict:
        """One call as this agent. The overrides are the rogue's: another `product` (REST), a token for
        another `purpose`, another endpoint's `x_environment`; `step` names the misbehaviour in the journal."""
        from services.answer.tokens import TokenUnavailable

        s = self.script
        self.n += 1
        number = s.numbers[self.n % len(s.numbers)]
        if product is None and s.sometimes and self.n % s.sometimes[0] == 0:  # now and then it asks for more than it holds
            product, step = s.sometimes[1], step or "asks for a product its application holds no grant for"
        trace = uuid.uuid4().hex
        entry = {"at": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                 "principal_id": s.principal, "interface": s.interface, "environment": s.environment, "trace_id": trace,
                 **({"step": step} if step else {})}
        t0 = time.perf_counter()
        try:
            token, label = await asyncio.to_thread(self.tokens.token, s.application, s.environment, purpose or s.purpose)
        except TokenUnavailable as e:  # refused at the token endpoint (a suspended agent): a credential event, no receipt
            entry.update(outcome="token_refused", reason=str(e), round_trip_ms=round((time.perf_counter() - t0) * 1000, 1))
            return self._record(entry)
        except OSError as e:
            entry.update(outcome="unreachable", reason=type(e).__name__)
            return self._record(entry)
        headers = {"Authorization": f"Bearer {token}", "X-Environment": x_environment or s.environment,
                   "traceparent": f"00-{trace}-{uuid.uuid4().hex[:16]}-01", "x-correlator": f"fleet-{self.n}"}
        shown = {"Authorization": f"Bearer <{label}>", **{k: v for k, v in headers.items() if k != "Authorization"}}
        try:
            if s.interface == "rest" or product:
                await self._rest(entry, headers, shown, number, product)
            else:
                await self._mcp(entry, headers, shown, number)
        except Exception as e:  # noqa: BLE001 — a fleet agent never dies of one call
            entry.update(outcome="error", reason=f"{type(e).__name__}: {str(e)[:200]}")
        entry["round_trip_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        return self._record(entry)

    async def _rest(self, entry: dict, headers: dict, shown: dict, number: int, product: str | None = None) -> None:
        import httpx2

        product = product or self.script.prefer[0]
        url = f"{self.answer_url}/p/{product}/{rest_path(product)}"
        body = body_for(product, number)
        entry["request"] = {"method": "POST", "url": url, "headers": shown, "body": body}
        async with httpx2.AsyncClient(timeout=30) as h:
            r = await h.post(url, json=body, headers=headers)
        payload = r.json() if r.content else None
        timings = server_timing(r.headers.get("server-timing"))
        entry.update(target=product, status=r.status_code, response=payload, receipt_id=r.headers.get("x-receipt-id"),
                     gateway_ms=timings.pop("gateway", None), timings=timings,
                     outcome="answered" if r.status_code == 200 else "refused",
                     code=None if r.status_code == 200 else (payload or {}).get("code"))

    async def _mcp(self, entry: dict, headers: dict, shown: dict, number: int) -> None:
        import httpx2
        from mcp import Client
        from mcp.client.streamable_http import streamable_http_client

        url = f"{self.answer_url}/mcp"
        async with httpx2.AsyncClient(headers=headers, timeout=30) as h:
            async with Client(streamable_http_client(url, http_client=h)) as c:
                if not self.tools or time.monotonic() - self.tools_at > TOOLS_REFRESH_S:
                    listed = sorted(t.name for t in (await c.list_tools()).tools)
                    entry["listed"] = listed
                    self.tools_at = time.monotonic()
                    if listed:  # an agent keeps the tools it knows: an empty list (suspended) doesn't erase them
                        self.tools = listed
                tool = next((t for p in self.script.prefer for t in self.tools if t.startswith(p)), None)
                if tool is None:
                    entry.update(outcome="no_tool", request={"method": "tools/list", "url": url, "headers": shown})
                    return
                if self.script.tills:
                    await self._find_tills(c)
                    if not self.open_tills:  # no store is open: nothing to ask the network for
                        entry.update(outcome="idle", reason="no store has an active order")
                        return
                    number = self.open_tills[self.n % len(self.open_tills)]
                body = body_for(tool, number)
                entry["request"] = {"method": "tools/call", "url": url, "headers": shown, "tool": tool, "arguments": body}
                r = await c.call_tool(tool, body)
        meta = r.meta or {}
        text = r.content[0].text if r.content else None
        with contextlib.suppress(TypeError, ValueError):
            text = json.loads(text)
        entry.update(target=tool, status=meta.get("httpStatus"), response=text, receipt_id=meta.get("receiptId"),
                     gateway_ms=meta.get("gatewayMs"), timings=meta.get("timings") or {},
                     outcome="refused" if r.is_error else "answered",
                     code=(text or {}).get("code") if r.is_error and isinstance(text, dict) else None)

    async def _find_tills(self, c) -> None:
        """The tills of the stores with an active order, from the gateway's own site orders (a governed, receipted read as
        this agent), at most every ORDERS_TTL_S: a till QoS agent only asks about a store that is open."""
        if time.monotonic() - self.orders_at < ORDERS_TTL_S:
            return
        tool = next((t for t in self.tools if t.startswith("site-connectivity__list")), None)
        if tool is None:
            self.open_tills = []
            return
        r = await c.call_tool(tool, {})
        self.orders_at = time.monotonic()
        orders = []
        with contextlib.suppress(TypeError, ValueError, IndexError):
            orders = json.loads(r.content[0].text)
        sites = {o.get("siteRef") for o in orders if isinstance(o, dict) and o.get("state") == "ACTIVE"}
        self.open_tills = [n for site, tills in TILLS.items() if site in sites for n in tills]

    def _record(self, entry: dict) -> dict:
        self.counts[entry.get("code") or entry["outcome"]] += 1
        self.log.append(entry)
        if self.journal is not None:
            self.journal.append(entry)
        return entry


class Fleet:
    def __init__(self, answer_url: str | list[str], scripts=FLEET, clock=time.monotonic, tokens: dict | None = None):
        self.agents = {s.principal: Agent(s, answer_url, (tokens or {}).get(s.principal)) for s in scripts}
        self.clock = clock
        self.watched_at = float("-inf")
        self.answer_url = answer_url if isinstance(answer_url, str) else ", ".join(answer_url)
        self.run: dict = {}

    def watching(self) -> bool:
        return self.clock() - self.watched_at < WATCH_S

    def status(self, watch: bool = True) -> dict:
        if watch:
            self.watched_at = self.clock()
        return {"answer_url": self.answer_url, "watching": self.watching(), "watch_s": WATCH_S, "run": self.run_status(),
                "agents": [a.summary() for a in self.agents.values()]}

    async def tick(self) -> list[asyncio.Task]:
        """Start the calls that are due (one in flight per agent), only while watched."""
        if not self.watching():
            return []
        now, tasks = self.clock(), []
        for a in self.agents.values():
            if not a.busy and now >= a.next_at:
                a.busy, a.next_at = True, now + a.script.every_s

                async def run(agent=a):
                    try:
                        await agent.call()
                    finally:
                        agent.busy = False
                tasks.append(asyncio.create_task(run()))
        return tasks

    async def loop(self, every_s: float = 0.5) -> None:
        while True:
            if not self.run.get("running"):  # a run is the fleet's load: no ambient calls meanwhile
                await self.tick()
            await asyncio.sleep(every_s)

    async def rogue_script(self, seconds: float, started: float, scale: float = 1.0) -> None:
        """The rogue's own four misbehaviours, then it keeps calling. The operator's
        suspension is the fifth refusal, made at the desk: the harness does it mid-run, a presenter by hand."""
        rogue = self.agents.get(ROGUE)
        if rogue is None:
            return
        plan = [(2, {"product": "sim-swap-premium", "step": "outside its allow-list"}),
                (5, {"purpose": "dpv:ServiceProvision", "step": "a token for another purpose"}),
                (7, {"product": "fiber-availability", "step": "a product of another purpose"}),
                (10, {"x_environment": "production", "step": "the production endpoint, a sandbox token"})]
        loop = asyncio.get_running_loop()
        for at, kw in plan:
            await asyncio.sleep(max(0.0, started + at * scale - loop.time()))
            await rogue.call(**kw)
        await asyncio.sleep(max(0.0, started + 13 * scale - loop.time()))
        limit = 30
        await asyncio.gather(*(rogue.call(step="a burst past its own rate limit") for _ in range(limit + 10)))
        while loop.time() - started < seconds:  # and on: its next calls show the operator's suspension
            await asyncio.sleep(2.0 * scale)
            await rogue.call()

    def in_scope(self, applications: list[str] | None) -> dict[str, Agent]:
        """The agents of a run: all of them, or only those of the named applications ("Simulate requests")."""
        return {p: a for p, a in self.agents.items() if applications is None or a.script.application in applications}

    async def burst(self, seconds: float = 60.0, rate: float = 50.0, concurrency: int = 64,
                    events: list | None = None, rogue_scale: float = 1.0, applications: list[str] | None = None) -> list[dict]:
        """The agents at about `rate` calls a second in all, shared out by their `share`, each as itself, for `seconds`; the rogue on its script;
        `events` [(at_s, async fn)] run at their moment (the harness's suspensions and restores). `applications` limits the
        run to those applications' agents (the rogue's script runs only if its own is among them). Returns the journal."""
        seconds, rate = min(float(seconds), RUN_MAX_S), min(float(rate), RATE_MAX)
        journal: list[dict] = []
        scope = self.in_scope(applications)
        for a in scope.values():
            a.journal = journal
        regular = [a for p, a in scope.items() if p != ROGUE]
        credit = {id(a): 0.0 for a in regular}
        weight = sum(a.script.share for a in regular)

        def pick() -> Agent:  # smooth weighted round-robin: each agent in proportion to its share, evenly spread
            for a in regular:
                credit[id(a)] += a.script.share
            best = max(regular, key=lambda a: credit[id(a)])
            credit[id(best)] -= weight
            return best

        sem = asyncio.Semaphore(concurrency)
        loop = asyncio.get_running_loop()
        started = loop.time()
        self.run = {"running": True, "seconds": seconds, "rate": rate, "started_at": datetime.now(timezone.utc).isoformat(),
                    "applications": applications, "journal": journal}

        async def one(agent):
            async with sem:
                await agent.call()

        async def at(when, fn):
            await asyncio.sleep(max(0.0, started + when - loop.time()))
            await fn()

        side = [asyncio.create_task(self.rogue_script(seconds, started, rogue_scale))] if ROGUE in scope else []
        side += [asyncio.create_task(at(w, fn)) for w, fn in (events or [])]
        tasks, i = [], 0
        try:
            while (elapsed := loop.time() - started) < seconds:
                while i < int(elapsed * rate) + 1 and regular:
                    tasks.append(asyncio.create_task(one(pick())))
                    i += 1
                await asyncio.sleep(0.01)
            await asyncio.gather(*tasks, *side, return_exceptions=True)
        finally:
            for a in scope.values():
                a.journal = None
            self.run = {**self.run, "running": False, "elapsed_s": round(loop.time() - started, 1)}
        return journal

    def run_status(self) -> dict:
        r = self.run
        j = r.get("journal") or []
        out: Counter = Counter(e.get("code") or e["outcome"] for e in j)
        return {k: v for k, v in r.items() if k != "journal"} | {"calls": len(j), "outcomes": dict(out)} if r else {}


def create_app(fleet: Fleet, ambient: bool = True):
    from fastapi import FastAPI
    from fastapi.responses import JSONResponse

    @contextlib.asynccontextmanager
    async def lifespan(_app):
        task = asyncio.create_task(fleet.loop()) if ambient else None
        yield
        if task:
            task.cancel()

    app = FastAPI(title="Agent fleet", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    @app.get("/health")
    def health() -> dict:
        return {"ok": True, "agents": len(fleet.agents), "watching": fleet.watching(), "answer_url": fleet.answer_url}

    @app.get("/fleet")
    def status() -> dict:
        return fleet.status()

    @app.post("/fleet/run")
    async def run(body: dict | None = None):
        """Run the fleet: {seconds ≤ 120, rate ≤ 100, applications?}; one run at a time; it goes on in the background.
        `applications` (a list of application ids) limits the run to their agents; without a `rate` the run goes at
        SIMULATE_SPEEDUP times those agents' own pace ("Simulate requests"), else at 50 a second."""
        body = body or {}
        if fleet.run.get("running"):
            return JSONResponse({"ok": False, "reason": "The fleet is already running."}, status_code=409)
        applications = body.get("applications")
        if applications is not None:
            if not (isinstance(applications, list) and applications and all(isinstance(a, str) for a in applications)):
                return JSONResponse({"ok": False, "reason": "applications is a list of application ids."}, status_code=422)
            if not fleet.in_scope(applications):
                return JSONResponse({"ok": False, "reason": f"No fleet agent works for {', '.join(applications)}."}, status_code=404)
        scripts = [a.script for a in fleet.in_scope(applications).values()]
        seconds = float(body.get("seconds", 60))
        rate = float(body["rate"]) if body.get("rate") is not None else simulate_rate(scripts) if applications else 50.0
        if not (1 <= seconds <= RUN_MAX_S and 1 <= rate <= RATE_MAX):
            return JSONResponse({"ok": False, "reason": f"seconds 1…{RUN_MAX_S}, rate 1…{RATE_MAX:.0f}."}, status_code=422)
        fleet.run = {"running": True}
        asyncio.get_running_loop().create_task(fleet.burst(seconds, rate, applications=applications))
        return {"ok": True, "seconds": seconds, "rate": rate, "applications": applications,
                "ends_at": (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat(timespec="seconds").replace("+00:00", "Z")}

    @app.post("/agents/{principal_id}/call")
    async def call(principal_id: str):
        agent = fleet.agents.get(principal_id)
        if agent is None:
            return JSONResponse({"ok": False, "reason": f"No fleet agent {principal_id}."}, status_code=404)
        return {"ok": True, **await agent.call()}

    return app


def main(argv: list[str] | None = None) -> int:
    import uvicorn

    parser = argparse.ArgumentParser(prog="sim.fleet", description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--answer", default=os.environ.get("ANSWER_URL", "http://127.0.0.1:8700"))
    args = parser.parse_args(argv)
    fleet = Fleet(args.answer)
    print(f"agent fleet on http://127.0.0.1:{args.port} · {len(fleet.agents)} agents · answer service {args.answer} · "
          f"calls only while watched ({WATCH_S:.0f} s after the Agents view last looked)", flush=True)
    uvicorn.run(create_app(fleet), host="127.0.0.1", port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
