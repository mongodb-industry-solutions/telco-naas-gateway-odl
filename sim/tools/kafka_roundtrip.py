"""Smoke test: publish one synthetic SIM-change envelope to Kafka and read it back.

Usage (from the repo root):  make kafka-smoke
                       or:  uv run python -m sim.tools.kafka_roundtrip

Needs KAFKA_BOOTSTRAP, KAFKA_SASL_USERNAME, KAFKA_SASL_PASSWORD in .env (see env.example).
The envelope is validated against schemas/event-envelope.schema.json
before it is sent. The subscriber's number is a synthetic E.164 from Ofcom's drama range
(sim/identity.py) and enters the envelope only as its sha256 hash.
"""

from __future__ import annotations

import json
import sys
import time
import uuid
from datetime import datetime, timezone

from sim.envelope import ORDER_STATE_TOPIC as TOPIC
from sim.envelope import envelope_validator, sim_change
from sim.identity import ESTATE_SIZE, msisdn, subscriber_id
from sim.kafka import REQUIRED_ENV, kafka_config, load_env

__all__ = ["REQUIRED_ENV", "TOPIC", "build_envelope", "envelope_validator", "kafka_config", "roundtrip"]


def build_envelope(subscriber_n: int = 1, now: datetime | None = None) -> dict:
    """One sim_change envelope for estate subscriber n (identity rule: sim/identity.py).

    The smoke script is both the source and the adapter, so event_time and received_time
    are the same clock reading, taken once, never invented.
    """
    return sim_change(subscriber_id(subscriber_n), msisdn(subscriber_n), now or datetime.now(timezone.utc))


def roundtrip(envelope: dict, config: dict, timeout_s: float = 30.0) -> dict:
    """Produce `envelope`, then read the exact partition/offset back and compare event_id."""
    from confluent_kafka import Consumer, KafkaException, Producer, TopicPartition

    delivered: dict = {}

    def on_delivery(err, msg):
        delivered.update(error=err, partition=msg.partition(), offset=msg.offset())

    started = time.perf_counter()
    producer = Producer(config)
    producer.produce(
        TOPIC,
        key=envelope["subject"]["msisdn_hash"],
        value=json.dumps(envelope).encode(),
        on_delivery=on_delivery,
    )
    if producer.flush(timeout_s) > 0 or not delivered:
        raise TimeoutError(f"not delivered to {TOPIC} within {timeout_s}s")
    delivery_error = delivered.pop("error")
    if delivery_error is not None:
        raise KafkaException(delivery_error)

    consumer = Consumer({**config, "group.id": f"d0-roundtrip-{uuid.uuid4()}", "enable.auto.commit": False})
    try:
        consumer.assign([TopicPartition(TOPIC, delivered["partition"], delivered["offset"])])
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            msg = consumer.poll(1.0)
            if msg is None:
                continue
            if msg.error():
                raise KafkaException(msg.error())
            echoed = json.loads(msg.value())
            if echoed.get("event_id") != envelope["event_id"]:
                raise AssertionError(f"read back {echoed.get('event_id')}, expected {envelope['event_id']}")
            return {**delivered, "ms": round((time.perf_counter() - started) * 1000)}
    finally:
        consumer.close()
    raise TimeoutError(f"no message at {TOPIC}[{delivered['partition']}]@{delivered['offset']} within {timeout_s}s")


def main() -> int:
    load_env()
    # Not the narrative set (sub-000001..010, v1.2 §4b): with the processor running, smoke events merge.
    envelope = build_envelope(ESTATE_SIZE)
    errors = sorted(envelope_validator().iter_errors(envelope), key=str)
    if errors:
        for e in errors:
            print(f"envelope invalid: {e.message}", file=sys.stderr)
        return 1
    try:
        result = roundtrip(envelope, kafka_config())
    except RuntimeError as e:
        print(f"config: {e}", file=sys.stderr)
        return 2
    print(
        f"round-trip ok event_id={envelope['event_id']} topic={TOPIC} "
        f"partition={result['partition']} offset={result['offset']} ms={result['ms']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
