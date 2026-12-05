"""Atlas Stream Processing helpers: workspace connection, pipeline rendering, mongosh runner.

Pipelines live in the repo as JSON templates (`ingest/<source>/pipeline.json`) with `{{db}}`, `{{window_hours_<family>}}`, `{{max_entries_<family>}}`,
`{{cluster_connection}}` and `{{kafka_connection}}` placeholders, rendered here at deploy time.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlsplit, urlunsplit

INGEST_DIR = Path(__file__).resolve().parent

# Connection names in the Stream Processing workspace's connection registry: `cluster` is the Atlas cluster, `kafka` the Kafka cluster.
DEFAULTS = {"cluster_connection": "cluster", "kafka_connection": "kafka"}


def with_credentials(workspace_uri: str, cluster_uri: str) -> str:
    """Put the cluster URI's user and password on the workspace URI.

    The workspace endpoint is plain mongodb://; Atlas's connect dialog adds --tls and
    --authenticationDatabase admin, so those go on as tls=true&authSource=admin.
    """
    cluster = urlsplit(cluster_uri)
    if not cluster.username:
        raise RuntimeError("MONGODB_URI has no user")
    ws = urlsplit(workspace_uri)
    # urlsplit leaves userinfo percent-encoded: decode first, or special characters get encoded twice.
    userinfo = f"{quote(unquote(cluster.username), safe='')}:{quote(unquote(cluster.password or ''), safe='')}"
    query = dict(parse_qsl(ws.query))
    query.setdefault("tls", "true")
    query.setdefault("authSource", "admin")
    netloc = f"{userinfo}@{ws.hostname}" + (f":{ws.port}" if ws.port else "")
    return urlunsplit((ws.scheme, netloc, ws.path or "/", urlencode(query), ""))


def render(template: str, values: dict) -> list:
    text = template
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", value)
    if "{{" in text:
        raise ValueError(f"unrendered placeholder in pipeline: {text[text.index('{{'):][:40]}")
    return json.loads(text)


def base_values() -> dict:
    return {**DEFAULTS, "db": os.environ.get("MONGODB_DB", "gateway")}


def windows(registry) -> dict:
    """`window_hours_<family>` for every windowed family, from the catalog: the family's `<family>.ts`
    field's retention_days × 24, and `max_entries_<family>` (the count cap). The retention was set from the spec's maxAge maximum at import (SimSwap r3.3,
    DeviceSwap r4.3: 2,400 h), so a product-driven window change is a catalog change, rendered at the next deploy."""
    out = {}
    for field in registry:
        family, _, leaf = field["field_id"].partition(".")
        if leaf == "ts" and field.get("retention_days"):
            out[f"window_hours_{family}"] = str(int(field["retention_days"]) * 24)
            if field.get("max_entries"):  # the count cap beside the time window: the smaller of the two wins
                out[f"max_entries_{family}"] = str(int(field["max_entries"]))
    return out


def pipeline_values(db) -> dict:
    """Everything a pipeline template needs: connections, database, and the windows read from the live catalog."""
    return {**base_values(), **windows(db["field_registry"].find({}, {"field_id": 1, "retention_days": 1, "max_entries": 1}))}


def load_pipeline(source: str, values: dict) -> list:
    return render((INGEST_DIR / source / "pipeline.json").read_text(encoding="utf-8"), values)


def pipeline_sha256(pipeline: list) -> str:
    return hashlib.sha256(json.dumps(pipeline, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def run_mongosh(script: Path, extra_env: dict, timeout_s: float = 300) -> tuple[list[str], dict | None]:
    """Run a mongosh script against the workspace. Returns (output lines, the last `RESULT <json>`)."""
    for name in ("MONGODB_URI", "ASP_WORKSPACE_URI"):
        if not os.environ.get(name):
            raise RuntimeError(f"missing in .env: {name}")
    mongosh = shutil.which("mongosh")
    if not mongosh:
        raise RuntimeError("mongosh not on PATH")
    workspace = with_credentials(os.environ["ASP_WORKSPACE_URI"], os.environ["MONGODB_URI"])
    proc = subprocess.run(
        [mongosh, workspace, "--quiet", "--file", str(script)],
        env={**os.environ, **extra_env}, capture_output=True, text=True, timeout=timeout_s,
    )
    lines, result = [], None
    for line in proc.stdout.splitlines():
        if line.startswith("RESULT "):
            result = json.loads(line.removeprefix("RESULT "))
        else:
            lines.append(line)
    if proc.returncode != 0 or proc.stderr.strip():
        lines.append(proc.stderr.strip().replace(workspace, "<workspace>"))
    if proc.returncode != 0:
        raise RuntimeError("mongosh failed: " + " | ".join(l for l in lines if l)[-500:])
    return lines, result
