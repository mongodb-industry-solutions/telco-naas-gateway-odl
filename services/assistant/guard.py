"""The ledger assistant's guard: the second of its two guards, in code, before any tool call leaves.

The first guard is the credential: the Atlas MCP configuration `agw-ledger-assistant` is read-only, with the project
role Project Data Access Read Only, so the server lists no write tools and a `$out` or `$merge` fails for want of
write permission. But that role reads every cluster and database in the project, and Atlas roles can't be narrowed to
one database. This guard narrows the agent's reach to the gateway's ledger: authority only narrows, as for every
other principal. It is deterministic code, not an instruction in a prompt, and it decides on the call's
arguments alone:

- **tools:** an allow-list. No `list-databases` (other teams' database names), no `atlas-*` management tool, no
  `export`, `aggregate-db`, `list-connections` or anything that writes;
- **cluster and project:** `remote-atlas-connect` reaches the ledger's cluster (`gateway-demo` unless `ATLAS_CLUSTER_NAME`
  names another) in the configured project, nothing else;
- **database:** the gateway's own (`MONGODB_DB`, `gateway`), named on every data call;
- **collections:** the ledger and what explains it. `credentials` (the agents' secret hashes) and `subscriber_facts`
  (the subscribers' fact records) are never readable: the assistant answers about decisions, not about subscribers.
  Principals are `buyers` documents (`kind: principal`); there is no collection of their own;
- **pipelines:** an allow-list of stages, walked through `$facet` and the sub-pipelines of `$lookup` and
  `$unionWith`; every collection a stage names is checked like the call's own; `$out` and `$merge` never pass;
- **server-side JavaScript** (`$where`, `$function`, `$accumulator`) is refused anywhere in the arguments.

A refusal names its reason, is returned to the model as the tool's result, and is printed to stdout.
"""

from __future__ import annotations

import os
from typing import Any

CONFIG_NAME = "agw-ledger-assistant"
DEFAULT_CLUSTER = "gateway-demo"  # the default cluster name; ATLAS_CLUSTER_NAME names the reader's
CONNECT = "remote-atlas-connect"
DATA_TOOLS = frozenset({"find", "aggregate", "count", "list-collections", "collection-schema", "collection-indexes"})
TOOLS = DATA_TOOLS | {CONNECT}
COLLECTIONS = frozenset({"receipts", "usage_rollups", "products", "grants", "buyers", "subscriptions",
                         "credential_events", "product_events"})
NEVER = {"credentials": "the agents' secret hashes", "subscriber_facts": "subscribers' fact records"}
STAGES = frozenset({"$match", "$project", "$addFields", "$set", "$unset", "$group", "$sort", "$limit", "$skip",
                    "$count", "$unwind", "$facet", "$bucket", "$bucketAuto", "$sortByCount", "$replaceRoot",
                    "$replaceWith", "$lookup", "$unionWith", "$graphLookup", "$sample"})
JAVASCRIPT = frozenset({"$where", "$function", "$accumulator"})


def database() -> str:
    return os.environ.get("MONGODB_DB", "gateway")


def cluster() -> str:
    """The one cluster the assistant may connect to: a setting, not a constant, because a reader's ledger lives in a
    cluster of their own. Read on every call, so a test can set it."""
    return os.environ.get("ATLAS_CLUSTER_NAME") or DEFAULT_CLUSTER


def check(tool: str, args: dict | None, project_id: str | None = None) -> str | None:
    """None if the call may go to the MCP server; otherwise the reason it may not."""
    args = args or {}
    if tool not in TOOLS:
        return f"tool {tool!r} is not one the assistant may use"
    if js := sorted(_operators(args) & JAVASCRIPT):
        return f"server-side JavaScript ({', '.join(js)}) is not allowed"
    if tool == CONNECT:
        return _connect(args, project_id)
    db = args.get("database", args.get("db"))
    if db != database():
        return f"database {db!r} is outside the gateway's ledger ({database()!r} only)"
    if tool != "list-collections" and (reason := _collection(args.get("collection"))):
        return reason
    if tool == "aggregate":
        pipeline = args.get("pipeline")
        if not isinstance(pipeline, list):
            return "an aggregate needs its pipeline as a list of stages"
        return _pipeline(pipeline)
    return None


def checked(tool: str, args: dict | None, project_id: str | None = None) -> str | None:
    """`check`, with every refusal printed to stdout."""
    reason = check(tool, args, project_id)
    if reason:
        print(f"assistant-guard: refused {tool}: {reason}", flush=True)
    return reason


def refusal(reason: str) -> str:
    """The tool result the model sees in place of the call."""
    return f"Refused by the assistant's guard, not sent to the database: {reason}."


def _connect(args: dict, project_id: str | None) -> str | None:
    clusters = {k: v for k, v in args.items() if "cluster" in k.lower()}
    if not clusters:
        return "a connection must name its cluster"
    if any(v != cluster() for v in clusters.values()):
        return f"cluster {next(iter(clusters.values()))!r} is outside the gateway's ledger ({cluster()!r} only)"
    projects = {k: v for k, v in args.items() if "project" in k.lower() or "group" in k.lower()}
    if projects and (not project_id or any(v != project_id for v in projects.values())):
        return "the project is not the gateway's"
    return None


def _collection(name: Any) -> str | None:
    if name in NEVER:
        return f"collection {name!r} is never readable ({NEVER[name]})"
    if name not in COLLECTIONS:
        return f"collection {name!r} is not one the assistant may read"
    return None


def _target(ref: Any) -> str | None:
    """A stage's other collection: a name, or {db, coll}."""
    if isinstance(ref, dict):
        if ref.get("db", database()) != database():
            return f"database {ref.get('db')!r} is outside the gateway's ledger ({database()!r} only)"
        ref = ref.get("coll")
    return _collection(ref)


def _pipeline(stages: list) -> str | None:
    for stage in stages:
        if not isinstance(stage, dict) or len(stage) != 1:
            return "each pipeline stage must be one operator"
        (op, spec), = stage.items()
        if op not in STAGES:
            return f"stage {op} is not allowed"
        reason = None
        if op == "$facet":
            if not isinstance(spec, dict):
                return "$facet takes named pipelines"
            reason = next((r for p in spec.values() if (r := _sub(p))), None)
        elif op in ("$lookup", "$graphLookup"):
            if not isinstance(spec, dict):
                return f"{op} takes a document"
            reason = (f"{op} names a database" if "db" in spec and spec["db"] != database() else None) or (
                _target(spec.get("from")) if "from" in spec or op == "$graphLookup" else None)
            reason = reason or ("pipeline" in spec and _sub(spec["pipeline"])) or None
        elif op == "$unionWith":
            if isinstance(spec, dict):
                reason = _target(spec) or ("pipeline" in spec and _sub(spec["pipeline"])) or None
            else:
                reason = _target(spec)
        if reason:
            return reason
    return None


def _sub(pipeline: Any) -> str | None:
    return _pipeline(pipeline) if isinstance(pipeline, list) else "a sub-pipeline must be a list of stages"


def _operators(value: Any) -> set[str]:
    """Every `$` key anywhere in the arguments."""
    if isinstance(value, dict):
        return {k for k in value if isinstance(k, str) and k.startswith("$")} | {
            o for v in value.values() for o in _operators(v)}
    if isinstance(value, list):
        return {o for v in value for o in _operators(v)}
    return set()
