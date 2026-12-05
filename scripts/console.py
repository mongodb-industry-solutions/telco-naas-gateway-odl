"""Run the console locally: the FastAPI backend and the Next.js front end together, with the services behind them.

Usage (from the repo root):  make dashboard   (= uv run python scripts/console.py)
  backend   uvicorn backend.main:app  on http://localhost:8000   (the API, /events, /scenarios)
  frontend  next dev (frontend/)      on http://localhost:3000   (open this one; it forwards to the backend)
  answer    services.answer           on http://127.0.0.1:8700   (the Product call; writes the receipts; its token endpoint,
                                                                  after scripts/agents.py provision makes any missing
                                                                  credential)
  receiver  services.receiver         on http://127.0.0.1:8500   (the device, roaming and consent levers post to it;
                                                                  reused if `make receiver` runs)
  sink      sim.partner_sink          on http://127.0.0.1:8600   (every partner's callback; the 504 lever sets it;
                                                                  reused if `make sink` runs)
  emission  services.emission         (no port)                  (governs and delivers every push, from now)
  desk      services.desk             on http://127.0.0.1:8900   (the Studio's writes; the only writer of products)
  fleet     sim.fleet                 on http://127.0.0.1:8680   (the scripted agents, each with its own token)
  fulfilment services.fulfilment_stub on http://127.0.0.1:8640   (the simulated fulfilment layer behind the action
                                                                  products, Alpenmarkt's sites and tills; reused if
                                                                  `make fulfilment-stub` runs)
  metering  services.metering         (no port)                  (usage rollups from the receipts, every 60 s)
  assistant services.assistant        on http://127.0.0.1:8950   ("Ask the ledger"; configured in .env, optional)

Run `make install` once first (it runs npm ci in frontend/). Ctrl+C stops them all, including Node's child processes.
The answer service needs MONGODB_URI too (it writes the receipts; the console never does).
Needs MONGODB_URI_READONLY, MONGODB_DB and ASP_WORKSPACE_URI in .env (see env.example).
"""

from __future__ import annotations

import os
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BACKEND_PORT = int(os.environ.get("BACKEND_PORT", "8000"))
FRONTEND_PORT = int(os.environ.get("FRONTEND_PORT", "3000"))
ANSWER_PORT = int(os.environ.get("ANSWER_PORT", "8700"))
RECEIVER_PORT = int(os.environ.get("RECEIVER_PORT", "8500"))
SINK_PORT = int(os.environ.get("SINK_PORT", "8600"))
DESK_PORT = int(os.environ.get("DESK_PORT", "8900"))
FLEET_PORT = int(os.environ.get("FLEET_PORT", "8680"))
ASSISTANT_PORT = int(os.environ.get("ASSISTANT_PORT", "8950"))
FULFILMENT_PORT = int(os.environ.get("FULFILMENT_PORT", "8640"))


def port_up(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def stop(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if os.name == "nt":  # npm.cmd → node: terminate() would leave the node server running
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
    else:
        proc.send_signal(signal.SIGINT)
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()


def main() -> int:
    npm = shutil.which("npm")
    if not npm:
        print("console: npm not found; install Node.js 22+", file=sys.stderr)
        return 2
    if not (REPO / "frontend" / "node_modules").exists():
        print("console: run `make install` first (it runs npm ci in frontend/)", file=sys.stderr)
        return 2
    env = {**os.environ, "BACKEND_URL": os.environ.get("BACKEND_URL", f"http://localhost:{BACKEND_PORT}"),
           "ANSWER_URL": os.environ.get("ANSWER_URL", f"http://127.0.0.1:{ANSWER_PORT}"),
           "RECEIVER_URL": os.environ.get("RECEIVER_URL", f"http://127.0.0.1:{RECEIVER_PORT}"),
           "SINK_URL": os.environ.get("SINK_URL", f"http://127.0.0.1:{SINK_PORT}"),
           "DESK_URL": os.environ.get("DESK_URL", f"http://127.0.0.1:{DESK_PORT}"),
           "FLEET_URL": os.environ.get("FLEET_URL", f"http://127.0.0.1:{FLEET_PORT}"),
           "ASSISTANT_URL": os.environ.get("ASSISTANT_URL", f"http://127.0.0.1:{ASSISTANT_PORT}"),
           "FULFILMENT_URL": os.environ.get("FULFILMENT_URL", f"http://127.0.0.1:{FULFILMENT_PORT}")}
    env["PARTNER_SINK_URL"] = env["SINK_URL"]  # emission delivers where the console's lever sets the mode
    # every caller authenticates; any missing credential or the signing key is made first (idempotent)
    if subprocess.run([sys.executable, str(REPO / "scripts" / "agents.py"), "provision"], cwd=REPO, env=env).returncode:
        print("console: the principals' credentials couldn't be provisioned (above); stopping", file=sys.stderr)
        return 2
    # the simulated fulfilment layer: what the action products ask; the answer service and the console's card reach it
    fulfilment = None if port_up(FULFILMENT_PORT) else subprocess.Popen(
        [sys.executable, "-m", "services.fulfilment_stub", "--port", str(FULFILMENT_PORT)], cwd=REPO, env=env)
    # the answer service: the Product call's other end; it writes the receipts, in its own process
    answer = subprocess.Popen([sys.executable, "-m", "services.answer", "--port", str(ANSWER_PORT)], cwd=REPO, env=env)
    # the receiver: the door the Sandbox's device, roaming and consent levers post to
    receiver = None if port_up(RECEIVER_PORT) else subprocess.Popen(
        [sys.executable, "-m", "services.receiver", "--port", str(RECEIVER_PORT)], cwd=REPO, env=env)
    # the partner sink and the emission service: pushes from now (no backfill of earlier arrivals)
    sink = None if port_up(SINK_PORT) else subprocess.Popen(
        [sys.executable, "-m", "sim.partner_sink", "--port", str(SINK_PORT)], cwd=REPO, env=env)
    emission = subprocess.Popen([sys.executable, "-m", "services.emission", "--from-now"], cwd=REPO, env=env)
    # the desk: the Studio's writes, in its own process on its own credential; the console only asks
    desk = subprocess.Popen([sys.executable, "-m", "services.desk", "--port", str(DESK_PORT), "--session", "dev"], cwd=REPO, env=env)
    # the agent fleet: six scripted agents with their own tokens, calling the answer service while watched
    fleet = subprocess.Popen([sys.executable, "-m", "sim.fleet", "--port", str(FLEET_PORT), "--answer", env["ANSWER_URL"]], cwd=REPO, env=env)
    # metering: usage rollups, a rebuildable view of the receipts, every 60 s (the Settlement page reads them)
    metering = subprocess.Popen([sys.executable, "-m", "services.metering"], cwd=REPO, env=env)
    # the ledger assistant: "Ask the ledger", read-only through the MongoDB MCP server
    assistant = subprocess.Popen([sys.executable, "-m", "services.assistant", "--port", str(ASSISTANT_PORT)], cwd=REPO, env=env)
    # keep-alive longer than Next's proxy reuses a socket: at uvicorn's 5 s it could close one as the proxy sent on it
    # (ECONNRESET, a 500 in the browser; lib/feeds.js)
    backend = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1",
                                "--port", str(BACKEND_PORT), "--log-level", "warning", "--timeout-keep-alive", "75"], cwd=REPO, env=env)
    frontend = subprocess.Popen([npm, "run", "dev", "--", "--port", str(FRONTEND_PORT)], cwd=REPO / "frontend", env=env)
    # Munich Marienplatz open after every launch: scripts/warm_up.py waits for the services, orders it through the
    # gateway unless it already has an order, and ends (AGW_WARM_UP=manual skips it)
    warm = None if os.environ.get("AGW_WARM_UP") == "manual" else subprocess.Popen(
        [sys.executable, str(REPO / "scripts" / "warm_up.py"), "--backend", f"http://127.0.0.1:{BACKEND_PORT}",
         "--answer", env["ANSWER_URL"], "--fulfilment", env["FULFILMENT_URL"]], cwd=REPO, env=env)
    print(f"console: http://localhost:{FRONTEND_PORT}  (backend http://localhost:{BACKEND_PORT}, answer service "
          f"http://127.0.0.1:{ANSWER_PORT}, receiver http://127.0.0.1:{RECEIVER_PORT}"
          f"{' already running' if receiver is None else ''}, partner sink http://127.0.0.1:{SINK_PORT}"
          f"{' already running' if sink is None else ''}, fulfilment stub http://127.0.0.1:{FULFILMENT_PORT}"
          f"{' already running' if fulfilment is None else ''}, emission, desk http://127.0.0.1:{DESK_PORT}, agent fleet "
          f"http://127.0.0.1:{FLEET_PORT}, metering, assistant http://127.0.0.1:{ASSISTANT_PORT})"
          f"  Ctrl+C stops them",
          flush=True)
    procs = {"answer service": answer, "backend": backend, "frontend": frontend, "emission service": emission, "desk": desk,
             "agent fleet": fleet, "metering": metering, "assistant": assistant}
    if receiver is not None:
        procs["receiver"] = receiver
    if sink is not None:
        procs["partner sink"] = sink
    if fulfilment is not None:
        procs["fulfilment stub"] = fulfilment
    try:
        while all(p.poll() is None for p in procs.values()):
            time.sleep(0.5)
        failed = next(n for n, p in procs.items() if p.poll() is not None)
        print(f"console: the {failed} stopped; stopping the others", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        if warm is not None:
            stop(warm)
        stop(frontend)
        stop(backend)
        stop(answer)
        stop(emission)
        stop(desk)
        stop(fleet)
        stop(metering)
        stop(assistant)
        for extra in (receiver, sink, fulfilment):
            if extra is not None:
                stop(extra)


if __name__ == "__main__":
    sys.exit(main())
