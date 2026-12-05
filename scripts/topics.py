"""The three Kafka topics: create them, or delete and create them from scratch.

  uv run python scripts/topics.py ensure      create what is missing (1 partition, 7-day retention); report drift, change nothing
  uv run python scripts/topics.py recreate    delete the three topics (and the retired provisioning.sim-change), then create them

`recreate` drops every event on the three topics, so it refuses while a lock file is held (`.demo/lock.json`). Stop the
processors first and redeploy them with `--recreate` afterwards: a processor's checkpoint points into the old topic.
Kafka client configuration comes from .env through `sim.kafka`, as for every /sim tool; nothing here reads a value.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingest import demo_lock  # noqa: E402
from sim.envelope import LEGACY_ORDER_STATE_TOPIC, TOPIC_PARTITIONS, TOPIC_RETENTION_MS, TOPICS  # noqa: E402
from sim.kafka import kafka_config, load_env  # noqa: E402

TOPIC_CONFIG = {"retention.ms": str(TOPIC_RETENTION_MS), "cleanup.policy": "delete"}


def existing(admin, timeout_s: float = 30.0) -> dict:
    return admin.list_topics(timeout=timeout_s).topics


def new_topic(name: str):
    from confluent_kafka.admin import NewTopic

    return NewTopic(name, num_partitions=TOPIC_PARTITIONS, replication_factor=-1, config=dict(TOPIC_CONFIG))


def wait(futures: dict, timeout_s: float = 60.0) -> dict[str, str | None]:
    """Each topic's outcome: None when the operation succeeded, else the broker's message."""
    out = {}
    for name, future in futures.items():
        try:
            future.result(timeout_s)
            out[name] = None
        except Exception as e:  # the admin API raises KafkaException; the message is what the operator needs
            out[name] = str(e)
    return out


def drift(admin, name: str, timeout_s: float = 30.0) -> list[str]:
    """How an existing topic differs from the plan: partition count and the two configs. Reported, never altered."""
    from confluent_kafka.admin import ConfigResource

    meta = existing(admin, timeout_s)[name]
    found = []
    if len(meta.partitions) != TOPIC_PARTITIONS:
        found.append(f"partitions={len(meta.partitions)} (want {TOPIC_PARTITIONS})")
    resource = ConfigResource(ConfigResource.Type.TOPIC, name)
    entries = next(iter(admin.describe_configs([resource]).values())).result(timeout_s)
    for key, want in TOPIC_CONFIG.items():
        got = entries[key].value if key in entries else None
        if got != want:
            found.append(f"{key}={got} (want {want})")
    return found


def ensure(admin, names=TOPICS, timeout_s: float = 30.0) -> list[dict]:
    """Create the missing topics. One row per topic: `created`, `ok`, or `drift` (with what differs), or `error`."""
    have = existing(admin, timeout_s)
    missing = [n for n in names if n not in have]
    outcomes = wait(admin.create_topics([new_topic(n) for n in missing]), timeout_s) if missing else {}
    rows = []
    for name in names:
        if name in outcomes:
            rows.append({"topic": name, "status": "error" if outcomes[name] else "created", "detail": outcomes[name]})
        else:
            found = drift(admin, name, timeout_s)
            rows.append({"topic": name, "status": "drift" if found else "ok", "detail": "; ".join(found) or None})
    return rows


def recreate(admin, names=TOPICS, timeout_s: float = 30.0, settle_s: float = 60.0, sleep=time.sleep) -> list[dict]:
    """Delete `names` and the retired topic (when present), wait until the broker has dropped them, create `names`."""
    doomed = [n for n in (*names, LEGACY_ORDER_STATE_TOPIC) if n in existing(admin, timeout_s)]
    errors = {k: v for k, v in wait(admin.delete_topics(doomed, operation_timeout=timeout_s), timeout_s).items() if v} \
        if doomed else {}
    if errors:
        return [{"topic": n, "status": "error", "detail": f"delete: {m}"} for n, m in errors.items()]
    deadline = time.monotonic() + settle_s
    while any(n in existing(admin, timeout_s) for n in doomed):  # deletion is asynchronous on Confluent Cloud
        if time.monotonic() > deadline:
            return [{"topic": n, "status": "error", "detail": "still present after delete"} for n in doomed
                    if n in existing(admin, timeout_s)]
        sleep(2)
    return ensure(admin, names, timeout_s)


def main(argv: list[str]) -> int:
    if len(argv) != 1 or argv[0] not in ("ensure", "recreate"):
        print(__doc__, file=sys.stderr)
        return 2
    action = argv[0]
    if action == "recreate":
        why = demo_lock.refusal("recreate the topics")
        if why:
            print(why, file=sys.stderr)
            return 1
    load_env()
    try:
        from confluent_kafka.admin import AdminClient

        admin = AdminClient(kafka_config())
    except RuntimeError as e:
        print(f"config: {e}", file=sys.stderr)
        return 2
    rows = (ensure if action == "ensure" else recreate)(admin)
    for row in rows:
        print(f"{row['status']:8}{row['topic']}" + (f"  {row['detail']}" if row["detail"] else ""))
    return 0 if all(r["status"] in ("created", "ok") for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
