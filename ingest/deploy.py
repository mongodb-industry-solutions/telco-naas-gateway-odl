"""Deploy and operate the ingest stream processors from the pipelines versioned in this repo.

Usage (from the repo root):
  make ingest-deploy                                    # = uv run python -m ingest.deploy deploy   (all three)
  uv run python -m ingest.deploy deploy [--processor NAME] [--recreate]
  uv run python -m ingest.deploy status [--processor NAME]
  make ingest-stop                                      # = uv run python -m ingest.deploy stop     (all three)

One processor per source system: sim-change (provisioning.order-state), nef-monitoring
(nef.monitoring), consent-changes (consent.changes). Without --processor every command acts on all of them.
Processors bill by the hour while they run (SP10 ≈ $0.19/h each, ≈ $0.57/h for three), so stop them when not in use.
While a lock file is held (ingest/demo_lock.py: another tool may hold one while it uses the processors), `stop` and
`deploy --recreate` refuse. `--force` overrides.

Templates are rendered at deploy with the connections, the database and the windows read from the live catalog
(`<db>.field_registry`: a family's `<family>.ts` retention). Every deployment is appended to
`<db>.ingest_deployments` (processor, action, pipeline sha256, git commit, time). `deploy` compares the rendered
pipeline with the last recorded one per processor: unchanged → ensure started; changed (the template or the
catalog's window) → refuse unless --recreate, which drops the processor and replays its topic from `earliest`.
Replay is safe because the merge is idempotent, but it does not re-project.

Needs MONGODB_URI, MONGODB_DB and ASP_WORKSPACE_URI in .env (see env.example); mongosh on PATH.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone

from ingest import demo_lock
from ingest.asp import INGEST_DIR, base_values, load_pipeline, pipeline_sha256, pipeline_values, run_mongosh
from sim.kafka import load_env

# Processor → its pipeline directory under ingest/, in deploy order.
PROCESSORS = {"sim-change": "sim_change", "nef-monitoring": "nef_monitoring", "consent-changes": "consent_changes"}
PROCESSOR, SOURCE_DIR = "sim-change", "sim_change"  # the original processor: the console's status strip and the checks key on it
DLQ_COLL = "ingest_dlq"
DEPLOYMENTS_COLL = "ingest_deployments"
DEPLOY_JS = INGEST_DIR / "deploy.js"


def _db():
    from pymongo import MongoClient

    return MongoClient(os.environ["MONGODB_URI"], appname="agent-gateway-demo/ingest.deploy")[base_values()["db"]]


def _git_commit() -> str:
    try:
        head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True, check=True).stdout.strip()
        return head + ("-dirty" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def _run(env: dict) -> dict:
    lines, result = run_mongosh(DEPLOY_JS, env)
    for line in lines:
        if line.strip():
            print(f"mongosh: {line}")
    return result or {}


def mongosh(action: str, pipeline: list | None = None, name: str = PROCESSOR) -> dict:
    values = base_values()
    return _run({
        "INGEST_ACTION": action,
        "INGEST_PROCESSOR": name,
        "INGEST_PIPELINE": json.dumps(pipeline or []),
        "INGEST_DLQ": json.dumps({"connectionName": values["cluster_connection"], "db": values["db"], "coll": DLQ_COLL}),
    })


def statuses(names: list[str]) -> dict[str, dict]:
    """Every named processor's state and stats, in one mongosh call."""
    return _run({"INGEST_ACTION": "status-all", "INGEST_PROCESSORS": json.dumps(names)})


def status(name: str = PROCESSOR) -> dict:
    return statuses([name]).get(name, {"exists": False})


def _running(state: str | None) -> bool:
    return (state or "").upper() in ("STARTED", "RUNNING", "STARTING")


def _print_status(verb: str, st: dict, name: str = PROCESSOR) -> None:
    if not st.get("exists"):
        print(f"{verb} processor={name} exists=False")
        return
    s = st.get("stats", {})
    print(
        f"{verb} processor={name} state={st.get('state')} input={s.get('inputMessageCount')} "
        f"output={s.get('outputMessageCount')} dlq={s.get('dlqMessageCount')} "
        f"offset_lag={s.get('kafkaTotalOffsetLag')} last_checkpoint={s.get('lastCheckpoint')}"
    )


def deploy_one(name: str, st: dict, recreate: bool, db, values: dict, fresh: bool = False) -> int:
    """`fresh` (after the topics were deleted and recreated) drops and recreates the processor even when its pipeline is
    unchanged: its checkpoint points into topics that were deleted, so starting it would resume from offsets that no longer exist."""
    pipeline = load_pipeline(PROCESSORS[name], values)
    sha = pipeline_sha256(pipeline)
    last = db[DEPLOYMENTS_COLL].find_one({"processor": name}, sort=[("deployed_at", -1)])

    if not st.get("exists"):
        action = "create"
    elif fresh:
        action = "recreate"
    elif last and last["pipeline_sha256"] == sha:
        if _running(st.get("state")):
            _print_status("unchanged", st, name)
            return 0
        action = "start"
    elif recreate:
        action = "recreate"
    else:
        recorded = last["pipeline_sha256"][:12] if last else "none"
        print(
            f"refusing: {name} runs pipeline {recorded}, repo has {sha[:12]}. Re-run with --recreate to drop it "
            f"and replay from earliest (entries already merged are not re-projected).",
            file=sys.stderr,
        )
        return 1

    st = mongosh(action, pipeline, name)
    if action != "start":
        db[DEPLOYMENTS_COLL].insert_one({
            "processor": name,
            "action": action,
            "pipeline_sha256": sha,
            "pipeline": json.dumps(pipeline),
            "git_commit": _git_commit(),
            "deployed_at": datetime.now(timezone.utc),
        })
    print(f"deployed processor={name} action={action} pipeline={sha[:12]}")
    _print_status("status", st, name)
    return 0


def deploy(recreate: bool, names: list[str] | None = None, fresh: bool = False) -> int:
    names = names or list(PROCESSORS)
    db = _db()
    values = pipeline_values(db)
    current = statuses(names)
    return max(deploy_one(n, current.get(n, {"exists": False}), recreate, db, values, fresh) for n in names)


def stop(names: list[str]) -> int:
    """Idempotent: Atlas refuses to stop a processor that isn't running, so only running ones are stopped."""
    for name, st in statuses(names).items():
        _print_status("stopped", mongosh("stop", name=name) if st.get("exists") and _running(st.get("state")) else st, name)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ingest.deploy", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_deploy = sub.add_parser("deploy", help="create, or ensure started; --recreate to change the pipeline")
    p_deploy.add_argument("--recreate", action="store_true")
    p_deploy.add_argument("--force", action="store_true", help="recreate even while a demo environment runs")
    p_status = sub.add_parser("status", help="state, counts, offset lag, last checkpoint")
    p_stop = sub.add_parser("stop", help="stop the processors (end of session)")
    p_stop.add_argument("--force", action="store_true", help="stop even while a demo environment runs")
    for p in (p_deploy, p_status, p_stop):
        p.add_argument("--processor", choices=list(PROCESSORS), help="one processor (default: all)")
    args = parser.parse_args(argv)
    names = [args.processor] if args.processor else list(PROCESSORS)

    if args.cmd == "stop" or (args.cmd == "deploy" and args.recreate):
        what = "stop the processors" if args.cmd == "stop" else "recreate the processors"
        reason = None if args.force else demo_lock.refusal(what)
        if reason:
            print(reason, file=sys.stderr)
            return 1
    load_env()
    try:
        if args.cmd == "deploy":
            return deploy(args.recreate, names)
        if args.cmd == "status":
            for name, st in statuses(names).items():
                _print_status("status", st, name)
        elif args.cmd == "stop":
            return stop(names)
    except RuntimeError as e:
        print(f"failed: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
