"""Kafka client configuration from .env, shared by every /sim tool (see env.example)."""

from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

REQUIRED_ENV = ("KAFKA_BOOTSTRAP", "KAFKA_SASL_USERNAME", "KAFKA_SASL_PASSWORD")


def env_file(root: Path = REPO_ROOT) -> Path:
    """The file AGW_ENV_FILE names, else this checkout's .env, else the main checkout's: a
    separate worktree has none of its own and finds it through the git common directory, as the
    assistant's config does. Only the path is resolved here; nothing reads the file but load_dotenv."""
    if os.environ.get("AGW_ENV_FILE"):
        return Path(os.environ["AGW_ENV_FILE"])
    here = root / ".env"
    if here.exists():
        return here
    import subprocess

    try:
        common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=root,
                                capture_output=True, text=True, check=True).stdout.strip()
        return Path(common).parent / ".env"
    except (OSError, subprocess.CalledProcessError):
        return here


def load_env() -> None:
    """The environment from env_file()."""
    from dotenv import load_dotenv

    load_dotenv(env_file())


def kafka_config() -> dict:
    missing = [name for name in REQUIRED_ENV if not os.environ.get(name)]
    if missing:
        raise RuntimeError(f"missing in .env: {', '.join(missing)}")
    return {
        "bootstrap.servers": os.environ["KAFKA_BOOTSTRAP"],
        "security.protocol": os.environ.get("KAFKA_SECURITY_PROTOCOL", "SASL_SSL"),
        "sasl.mechanisms": os.environ.get("KAFKA_SASL_MECHANISM", "PLAIN"),
        "sasl.username": os.environ["KAFKA_SASL_USERNAME"],
        "sasl.password": os.environ["KAFKA_SASL_PASSWORD"],
    }
