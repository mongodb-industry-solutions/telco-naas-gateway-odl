"""Simulated provisioning system: completed orders onto `provisioning.order-state` (the event envelope): SIM changes,
and changes to the call-forwarding service (the topic's name predates the call-forwarding changes).

Usage (from the repo root):
  uv run python -m sim.provisioning emit --subscriber N [--channel retail|care_line|self_serve|dealer|unknown]
  uv run python -m sim.provisioning forward --subscriber N --on|--off [--types unconditional,conditional_busy]
  uv run python -m sim.provisioning late --subscriber N [--hold-s 5]
  uv run python -m sim.provisioning replay --event-id provisioning:<uuid>
  uv run python -m sim.provisioning unknown

The simulator is both the source and the adapter. The payload is a TM Forum product-order
state-change notification (TMF622 v4.0.0 subset, schema_version "2"); ingest projects it. Every
timestamp is a clock reading taken when the thing happens. `late` is late for real: it reads the clock for event A, holds, reads it for event B,
publishes B first and A second. Nothing is backdated. Messages are keyed by subject.msisdn_hash.

Needs the Kafka variables in .env (see env.example). Exit codes: 0 ok · 1 failed · 2 configuration.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Callable, Iterable
from datetime import datetime, timezone

from sim.envelope import (CHANNELS, FORWARDING_TYPES, ORDER_STATE_TOPIC, envelope_validator, forwarding_change,
                          payload_validator, sim_change)
from sim.identity import UNKNOWN_MSISDN, UNKNOWN_SUBSCRIBER_ID, msisdn, subscriber_id
from sim.kafka import kafka_config, load_env

Publish = Callable[[bytes, bytes], tuple[int, int]]  # (key, value) -> (partition, offset)
Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def encode(envelope: dict) -> tuple[bytes, bytes]:
    for what, validator, doc in (("envelope", envelope_validator(), envelope), ("payload", payload_validator(), envelope["payload"])):
        errors = sorted(validator.iter_errors(doc), key=str)
        if errors:
            raise ValueError(f"{what} invalid: {errors[0].message}")
    return envelope["subject"]["msisdn_hash"].encode(), json.dumps(envelope).encode()


def _send(publish: Publish, envelope: dict) -> dict:
    partition, offset = publish(*encode(envelope))
    return {"envelope": envelope, "partition": partition, "offset": offset}


def emit(publish: Publish, n: int, channel: str = "retail", clock: Clock = utc_now, environment: str = "sandbox") -> list[dict]:
    """One SIM change. environment: sandbox for the narrative and the harness; production stands in for live traffic
    (the emission check's production fan-out; the ambient generator)."""
    return [_send(publish, sim_change(subscriber_id(n), msisdn(n), clock(), channel=channel, environment=environment))]


def forward(publish: Publish, n: int, types: tuple[str, ...] = ("unconditional",), clock: Clock = utc_now,
            environment: str = "sandbox") -> list[dict]:
    """One completed call-forwarding order: the service with `types` active, or off when `types` is empty."""
    return [_send(publish, forwarding_change(subscriber_id(n), msisdn(n), clock(), types, environment=environment))]


def late(
    publish: Publish, n: int, hold_s: float = 5.0, clock: Clock = utc_now, sleep: Callable[[float], None] = time.sleep,
    environment: str = "sandbox",
) -> list[dict]:
    """A happens first, B later; B is published first, A after it (A's received_time is its publish time)."""
    sid, e164 = subscriber_id(n), msisdn(n)
    t_a = clock()
    sleep(hold_s)
    t_b = clock()
    sent = [_send(publish, sim_change(sid, e164, t_b, environment=environment))]
    sent.append(_send(publish, sim_change(sid, e164, t_a, received_time=clock(), environment=environment)))
    return sent


def unknown(publish: Publish, clock: Clock = utc_now, environment: str = "sandbox") -> list[dict]:
    """One event for a subscriber outside the estate; ingest must route it to the DLQ."""
    return [_send(publish, sim_change(UNKNOWN_SUBSCRIBER_ID, UNKNOWN_MSISDN, clock(), environment=environment))]


def replay(publish: Publish, messages: Iterable[tuple[bytes, bytes]], event_id: str, topic: str = ORDER_STATE_TOPIC) -> list[dict]:
    """Re-publish the original message for `event_id`, byte for byte."""
    for key, value in messages:
        try:
            envelope = json.loads(value)
        except (TypeError, ValueError):
            continue
        if envelope.get("event_id") == event_id:
            partition, offset = publish(key, value)
            return [{"envelope": envelope, "partition": partition, "offset": offset}]
    raise LookupError(f"{event_id} not found on {topic} (retention is 7 days)")


class KafkaPublisher:
    """Publishes to one topic (provisioning's by default; the receiver and the NEF simulator name theirs)."""

    def __init__(self, config: dict, timeout_s: float = 30.0, topic: str = ORDER_STATE_TOPIC):
        from confluent_kafka import Producer

        self._producer = Producer(config)
        self._timeout_s = timeout_s
        self.topic = topic

    def warm_up(self) -> None:
        """Connect and authenticate now (one metadata round trip), so a timed event excludes the client handshake."""
        self._producer.list_topics(self.topic, timeout=self._timeout_s)

    def __call__(self, key: bytes, value: bytes) -> tuple[int, int]:
        from confluent_kafka import KafkaException

        delivered: dict = {}

        def on_delivery(err, msg):
            delivered.update(error=err, partition=msg.partition(), offset=msg.offset())

        self._producer.produce(self.topic, key=key, value=value, on_delivery=on_delivery)
        if self._producer.flush(self._timeout_s) > 0 or not delivered:
            raise TimeoutError(f"not delivered to {self.topic} within {self._timeout_s}s")
        if delivered["error"] is not None:
            raise KafkaException(delivered["error"])
        return delivered["partition"], delivered["offset"]


def read_topic(config: dict, timeout_s: float = 30.0, topic: str = ORDER_STATE_TOPIC) -> Iterable[tuple[bytes, bytes]]:
    """Every message currently on the topic, from the beginning; commits nothing."""
    import uuid

    from confluent_kafka import OFFSET_BEGINNING, Consumer, KafkaException, TopicPartition

    consumer = Consumer({**config, "group.id": f"sim-replay-{uuid.uuid4()}", "enable.auto.commit": False})
    try:
        partitions = consumer.list_topics(topic, timeout=timeout_s).topics[topic].partitions
        ends = {p: consumer.get_watermark_offsets(TopicPartition(topic, p), timeout=timeout_s)[1] for p in partitions}
        pending = {p for p, end in ends.items() if end > 0}
        consumer.assign([TopicPartition(topic, p, OFFSET_BEGINNING) for p in pending])
        deadline = time.monotonic() + timeout_s
        while pending and time.monotonic() < deadline:
            msg = consumer.poll(1.0)
            if msg is None:
                continue
            if msg.error():
                raise KafkaException(msg.error())
            yield msg.key(), msg.value()
            if msg.offset() + 1 >= ends[msg.partition()]:
                pending.discard(msg.partition())
    finally:
        consumer.close()


def _print(verb: str, sent: list[dict]) -> None:
    for s in sent:
        env = s["envelope"]
        print(
            f"{verb} event_id={env['event_id']} subscriber={env['subject'].get('subscriber_id')} "
            f"event_time={env['event_time']} received_time={env['received_time']} "
            f"partition={s['partition']} offset={s['offset']}"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sim.provisioning", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_emit = sub.add_parser("emit", help="one SIM change")
    p_emit.add_argument("--subscriber", type=int, required=True)
    p_emit.add_argument("--channel", choices=CHANNELS, default="retail")
    p_fwd = sub.add_parser("forward", help="one call-forwarding order: forwarding on (with its types) or off")
    p_fwd.add_argument("--subscriber", type=int, required=True)
    onoff = p_fwd.add_mutually_exclusive_group(required=True)
    onoff.add_argument("--on", action="store_true")
    onoff.add_argument("--off", action="store_true")
    p_fwd.add_argument("--types", default="unconditional", help=f"comma-separated, of {', '.join(FORWARDING_TYPES)}")
    p_late = sub.add_parser("late", help="two SIM changes, the older one published second")
    p_late.add_argument("--subscriber", type=int, required=True)
    p_late.add_argument("--hold-s", type=float, default=5.0)
    p_replay = sub.add_parser("replay", help="re-publish an event byte for byte")
    p_replay.add_argument("--event-id", required=True)
    sub.add_parser("unknown", help="one SIM change for a subscriber outside the estate")
    args = parser.parse_args(argv)

    load_env()
    try:
        config = kafka_config()
    except RuntimeError as e:
        print(f"config: {e}", file=sys.stderr)
        return 2
    publish = KafkaPublisher(config)
    try:
        if args.cmd == "emit":
            _print("emitted", emit(publish, args.subscriber, args.channel))
        elif args.cmd == "forward":
            types = tuple(t for t in args.types.split(",") if t) if args.on else ()
            _print("emitted", forward(publish, args.subscriber, types))
        elif args.cmd == "late":
            _print("emitted", late(publish, args.subscriber, args.hold_s))
        elif args.cmd == "replay":
            _print("replayed", replay(publish, read_topic(config), args.event_id))
        elif args.cmd == "unknown":
            _print("emitted", unknown(publish))
    except (LookupError, ValueError) as e:
        print(f"failed: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
