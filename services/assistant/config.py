"""The ledger assistant's settings: read from the repo's .env (copied from env.example), in this process only.

The Atlas MCP configuration's client id and secret (a read-only service account), the project id and an Anthropic API key
are the four names the assistant needs; without them "Ask the ledger" says it isn't configured. The secrets stay in this
process: never put into the environment, never printed, never returned. The optional names are not secret:
`ANTHROPIC_BASE_URL`, `ATLAS_CLUSTER_NAME` (the cluster's name in Atlas; `gateway-demo` unless set) and `MONGODB_DB`.

`AGW_ASSISTANT_SETTINGS` (a path) moves the settings out of that file: a **file** is read as the env file is; a
**directory** holds one file per name, each a one-line value. Still read in this process only; no value reaches the
environment.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from sim.kafka import env_file

NEEDED = ("ATLAS_MCP_CLIENT_ID", "ATLAS_MCP_CLIENT_SECRET", "ATLAS_GROUP_ID", "ANTHROPIC_API_KEY")
OPTIONAL = ("ANTHROPIC_BASE_URL", "ATLAS_CLUSTER_NAME", "MONGODB_DB")
DEFAULT_MODEL = "claude-opus-5-5"


def settings_override() -> Path | None:
    value = os.environ.get("AGW_ASSISTANT_SETTINGS")
    return Path(value) if value else None


@dataclass(frozen=True)
class Settings:
    values: dict = field(repr=False)  # never in a repr, a log line or a response
    missing: tuple[str, ...] = ()
    model: str = DEFAULT_MODEL

    @property
    def ready(self) -> bool:
        return not self.missing

    def __getitem__(self, name: str) -> str:
        return self.values[name]


def load(path: Path | None = None) -> Settings:
    from dotenv import dotenv_values

    path = path or settings_override() or env_file()
    if path.is_dir():  # one one-line file per name
        values = {}
        for name in NEEDED:
            try:
                values[name] = (path / name).read_text(encoding="utf-8").strip()
            except OSError:
                pass
    else:
        values = dotenv_values(path) if path.exists() else {}
    missing = tuple(k for k in NEEDED if not values.get(k))
    return Settings(values={k: values.get(k) or "" for k in (*NEEDED, *OPTIONAL)}, missing=missing,
                    model=os.environ.get("ASSISTANT_MODEL") or DEFAULT_MODEL)
