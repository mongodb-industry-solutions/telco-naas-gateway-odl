"""First-time set up: topics, data, credentials and the stream processors, in order (`make setup`).

Run it once after `make install` and after filling in .env (copied from env.example). Every step is safe to run again.
Each step calls code that ships in this repo; nothing here is new logic:

  1  check that the Stream Processing workspace has its two connections, `cluster` and `kafka` (created in the Atlas UI)
  2  scripts/topics.py ensure       the three Kafka topics
  3  sim.seeds load                 the synthetic subscribers and every reference seed (products, grants, buyers, ...)
  4  scripts/agents.py provision    the agents' credentials and the gateway's signing key (secrets to .demo/, hashes to the database)
  5  ingest.deploy deploy           the three stream processors

  uv run python scripts/setup.py             all five steps
  uv run python scripts/setup.py --check     step 1 and the configuration only: changes nothing

The stream processors bill by the hour while they run: `make ingest-stop` stops them.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

REQUIRED = ("MONGODB_URI", "MONGODB_URI_READONLY", "MONGODB_DB", "ASP_WORKSPACE_URI",
            "KAFKA_BOOTSTRAP", "KAFKA_SASL_USERNAME", "KAFKA_SASL_PASSWORD")
CHECK_JS = Path(__file__).with_name("check_connections.js")
STEPS = (
    ("the Kafka topics", [sys.executable, "scripts/topics.py", "ensure"]),
    ("the synthetic subscribers and the reference seeds", [sys.executable, "-m", "sim.seeds", "load"]),
    ("the agents' credentials and the signing key", [sys.executable, "scripts/agents.py", "provision"]),
    ("the three stream processors", [sys.executable, "-m", "ingest.deploy", "deploy"]),
)


def say(msg: str) -> None:
    print(f"setup: {msg}", flush=True)


def configured() -> bool:
    """Every required name is set (only the names are shown, never a value)."""
    from sim.kafka import env_file, load_env

    load_env()
    missing = [n for n in REQUIRED if not os.environ.get(n)]
    if missing:
        say(f"these names are empty in {env_file().name}: {', '.join(missing)}. Fill them in (see env.example) and run again.")
    return not missing


def connections_exist() -> bool:
    """Step 1: the workspace's connection registry has `cluster` (an Atlas cluster) and `kafka` (a Kafka cluster)."""
    from ingest.asp import base_values, run_mongosh

    values = base_values()
    wanted = {values["cluster_connection"]: "Atlas", values["kafka_connection"]: "Kafka"}
    try:
        _, found = run_mongosh(CHECK_JS, {})
    except RuntimeError as e:
        say(f"couldn't read the workspace's connections: {e}")
        say("check ASP_WORKSPACE_URI (Atlas: Stream Processing > your workspace > Connect > Shell) and that your IP is on the "
            "access list; the database user needs the atlasAdmin role to manage stream processors.")
        return False
    have = {c["name"]: c["type"] for c in found or []}
    missing = [f"`{name}` (the {kind} connection)" for name, kind in wanted.items() if name not in have]
    if missing:
        say(f"the workspace has no connection named {' and no connection named '.join(missing)}. Create it in the Atlas UI: "
            f"Stream Processing > your workspace > Configure > Connection Registry > Add Connection. Found: {sorted(have) or 'none'}.")
        return False
    say(f"1/5 the workspace's connections `{values['cluster_connection']}` and `{values['kafka_connection']}` exist")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="scripts/setup.py", description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="check the configuration and the connections; change nothing")
    args = parser.parse_args(argv)
    if not configured() or not connections_exist():
        return 2
    if args.check:
        say("the configuration and the connections are in place")
        return 0
    for n, (what, cmd) in enumerate(STEPS, 2):
        say(f"{n}/5 {what}")
        if subprocess.run(cmd, cwd=REPO).returncode:
            say(f"step {n} ({what}) failed: see above. Fix it and run `make setup` again; the earlier steps are safe to repeat.")
            return 1
    say("done. Next: `make dashboard`, then open http://localhost:3000. `make ingest-stop` stops the stream processors (they bill by the hour).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
