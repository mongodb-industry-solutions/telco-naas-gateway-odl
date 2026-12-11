"""Fit check: describe the three event topics on the Kafka cluster. Read-only.

Usage (from the repo root):  uv run python -m sim.tools.kafka_describe

Prints partition count, retention and cleanup policy per topic. Partition count matters for
Atlas Stream Processing tiers: SP2 allows 32 Kafka partitions, SP5 64, SP10 and up unlimited.
Same .env variables as kafka_roundtrip (see env.example).
"""

from __future__ import annotations

import sys

from sim.envelope import TOPICS
from sim.kafka import kafka_config, load_env

CONFIG_KEYS = ("retention.ms", "cleanup.policy")


def describe(config: dict, timeout_s: float = 30.0) -> list[dict]:
    from confluent_kafka.admin import AdminClient, ConfigResource

    admin = AdminClient(config)
    metadata = admin.list_topics(timeout=timeout_s)
    resources = [ConfigResource(ConfigResource.Type.TOPIC, t) for t in TOPICS if t in metadata.topics]
    configs = {r.name: f.result(timeout_s) for r, f in admin.describe_configs(resources).items()} if resources else {}

    rows = []
    for topic in TOPICS:
        meta = metadata.topics.get(topic)
        if meta is None:
            rows.append({"topic": topic, "exists": False})
            continue
        entries = configs.get(topic, {})
        rows.append({
            "topic": topic,
            "exists": True,
            "partitions": len(meta.partitions),
            **{key: entries[key].value if key in entries else None for key in CONFIG_KEYS},
        })
    return rows


def main() -> int:
    load_env()
    try:
        rows = describe(kafka_config())
    except RuntimeError as e:
        print(f"config: {e}", file=sys.stderr)
        return 2
    for row in rows:
        if not row["exists"]:
            print(f"MISSING {row['topic']}")
            continue
        print(
            f"ok      {row['topic']} partitions={row['partitions']} "
            f"retention.ms={row['retention.ms']} cleanup.policy={row['cleanup.policy']}"
        )
    return 0 if all(r["exists"] for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
