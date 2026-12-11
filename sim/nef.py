"""Simulated exposure function (NEF 5G / SCEF 4G): T8 monitoring notifications posted to the receiver.

Usage (from the repo root; the receiver must be running: make receiver):
  uv run python -m sim.nef device-change --subscriber N [--via nef|scef] [--association IMEI|IMEISV] [--external-id]
  uv run python -m sim.nef roaming --subscriber N --roaming on|off [--plmn 208-01]
  uv run python -m sim.nef multi --subscriber N [--reports 3]      # N device changes in one notification
  uv run python -m sim.nef retry --subscriber N                    # one notification, delivered twice
  uv run python -m sim.nef late --subscriber N [--hold-s 5]        # newer change delivered first, older second
  uv run python -m sim.nef unknown                                 # a number outside the estate
  uv run python -m sim.nef unprojected --subscriber N              # UE_REACHABILITY: no fact family takes it
  uv run python -m sim.nef raw-number --subscriber N               # bypasses the receiver: a raw number on the bus
  uv run python -m sim.nef replay --event-id nef:<16 hex>          # re-publish from nef.monitoring, byte for byte

The body is a MonitoringNotification, a documented subset of 3GPP TS 29.122 (schemas/nef-monitoring-notification
.schema.json): the subscription link and monitoringEventReports[], each with monitoringType, eventTime and the
subscriber as msisdn (TS 23.003: digits, no +) or externalId. Every eventTime is a clock reading taken when the change
happens; `late` holds for real and nothing is backdated. `raw-number` models a misbehaving adapter that skips the
receiver: its envelope carries the number and must land in the DLQ (_check = envelope).

Exit codes: 0 ok · 1 failed (a non-204 answer, or not found) · 2 configuration.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from collections.abc import Callable
from datetime import datetime, timezone

from sim.callback import RECEIVER, Post, http_post, report_line
from sim.envelope import utc_iso
from sim.identity import UNKNOWN_MSISDN, external_id, msisdn, msisdn_hash, subscriber_id

TOPIC = "nef.monitoring"
PATH = "/nef/notifications"
# Where this gateway's monitoring subscriptions live, per exposure function (the receiver accepts these only).
BASES = {"nef": "https://nef.sim.example/3gpp-monitoring-event/v1/",
         "scef": "https://scef.sim.example/3gpp-monitoring-event/v1/"}
KINDS = {"CHANGE_OF_IMSI_IMEI_ASSOCIATION": "imei-change", "ROAMING_STATUS": "roaming", "UE_REACHABILITY": "reachability"}

Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def subscription(via: str, monitoring_type: str, sid: str) -> str:
    return f"{BASES[via]}gateway/subscriptions/{KINDS[monitoring_type]}-{sid}"


def report(monitoring_type: str, at: datetime, number: str | None = None, ext: str | None = None, **fields) -> dict:
    who = {"externalId": ext} if ext else {"msisdn": number.lstrip("+")}  # TS 23.003 MSISDN: digits
    return {"monitoringType": monitoring_type, "eventTime": utc_iso(at), **who, **fields}


def device_report(n: int, at: datetime, association: str = "IMEI", by_external: bool = False) -> dict:
    return report("CHANGE_OF_IMSI_IMEI_ASSOCIATION", at, msisdn(n), external_id(n) if by_external else None,
                  imeiChange=association)


def notification(link: str, reports: list[dict]) -> dict:
    return {"subscription": link, "monitoringEventReports": reports}


def _send(post: Post, body: dict, what: str) -> dict:
    status, ids, detail = post(PATH, body)
    return {"what": what, "status": status, "event_ids": ids, "detail": detail, "body": body}


def device_change(post: Post, n: int, via: str = "nef", association: str = "IMEI", by_external: bool = False,
                  clock: Clock = utc_now) -> list[dict]:
    body = notification(subscription(via, "CHANGE_OF_IMSI_IMEI_ASSOCIATION", subscriber_id(n)),
                        [device_report(n, clock(), association, by_external)])
    return [_send(post, body, f"device-change via={via} subscriber={subscriber_id(n)}")]


def roaming(post: Post, n: int, on: bool, plmn: tuple[str, str] = ("208", "01"), via: str = "nef",
            clock: Clock = utc_now) -> list[dict]:
    rep = report("ROAMING_STATUS", clock(), msisdn(n), roamingStatus=on, plmnId={"mcc": plmn[0], "mnc": plmn[1]})
    body = notification(subscription(via, "ROAMING_STATUS", subscriber_id(n)), [rep])
    return [_send(post, body, f"roaming={'on' if on else 'off'} via={via} subscriber={subscriber_id(n)}")]


def multi(post: Post, n: int, reports: int = 3, gap_s: float = 0.2, via: str = "nef", clock: Clock = utc_now,
          sleep: Callable[[float], None] = time.sleep) -> list[dict]:
    """Changes accumulated by the exposure function, then delivered in one notification: N reports, N clock readings."""
    reps = []
    for i in range(reports):
        if i:
            sleep(gap_s)
        reps.append(device_report(n, clock()))
    body = notification(subscription(via, "CHANGE_OF_IMSI_IMEI_ASSOCIATION", subscriber_id(n)), reps)
    return [_send(post, body, f"multi reports={reports} via={via} subscriber={subscriber_id(n)}")]


def retry(post: Post, n: int, via: str = "nef", clock: Clock = utc_now) -> list[dict]:
    """The exposure function delivers, gets no answer it trusts, and delivers the same notification again."""
    body = notification(subscription(via, "CHANGE_OF_IMSI_IMEI_ASSOCIATION", subscriber_id(n)), [device_report(n, clock())])
    return [_send(post, body, f"device-change subscriber={subscriber_id(n)}"),
            _send(post, body, f"retry subscriber={subscriber_id(n)}")]


def late(post: Post, n: int, hold_s: float = 5.0, via: str = "nef", clock: Clock = utc_now,
         sleep: Callable[[float], None] = time.sleep) -> list[dict]:
    """A happens, then B; B is delivered first and A after it (A is late for real)."""
    link = subscription(via, "CHANGE_OF_IMSI_IMEI_ASSOCIATION", subscriber_id(n))
    a = notification(link, [device_report(n, clock())])
    sleep(hold_s)
    b = notification(link, [device_report(n, clock())])
    return [_send(post, b, f"B (newer) subscriber={subscriber_id(n)}"), _send(post, a, f"A (older, late) subscriber={subscriber_id(n)}")]


def unknown(post: Post, clock: Clock = utc_now) -> list[dict]:
    rep = report("CHANGE_OF_IMSI_IMEI_ASSOCIATION", clock(), UNKNOWN_MSISDN, imeiChange="IMEI")
    body = notification(subscription("nef", "CHANGE_OF_IMSI_IMEI_ASSOCIATION", "sub-999999"), [rep])
    return [_send(post, body, "device-change for a number outside the estate")]


def unprojected(post: Post, n: int, clock: Clock = utc_now) -> list[dict]:
    rep = report("UE_REACHABILITY", clock(), msisdn(n), reachabilityType="DATA")
    body = notification(subscription("nef", "UE_REACHABILITY", subscriber_id(n)), [rep])
    return [_send(post, body, f"UE_REACHABILITY subscriber={subscriber_id(n)}")]


def raw_number_envelope(n: int, at: datetime) -> dict:
    """What a misbehaving adapter would publish: the number left in the envelope's subject."""
    rep = device_report(n, at)
    return {"event_id": f"nef:{uuid.uuid4().hex[:16]}", "source": "nef", "event_type": "device_change",
            "event_time": utc_iso(at), "received_time": utc_iso(at),
            "subject": {"msisdn_hash": msisdn_hash(msisdn(n)), "subscriber_id": subscriber_id(n), "msisdn": msisdn(n)},
            "environment": "sandbox",
            "payload": {"subscription": subscription("nef", "CHANGE_OF_IMSI_IMEI_ASSOCIATION", subscriber_id(n)),
                        "reportIndex": 0, "report": {k: v for k, v in rep.items() if k != "msisdn"}},
            "schema_version": "1"}


def _print(results: list[dict]) -> int:
    for r in results:
        print(report_line("posted", r["what"], r["status"], r["event_ids"], r["detail"]))
    return 0 if all(r["status"] == 204 for r in results) else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sim.nef", description=__doc__.splitlines()[0])
    parser.add_argument("--receiver", default=RECEIVER)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("device-change")
    p.add_argument("--subscriber", type=int, required=True)
    p.add_argument("--via", choices=list(BASES), default="nef")
    p.add_argument("--association", choices=["IMEI", "IMEISV"], default="IMEI")
    p.add_argument("--external-id", action="store_true", help="identify the subscriber by externalId, not msisdn")
    p = sub.add_parser("roaming")
    p.add_argument("--subscriber", type=int, required=True)
    p.add_argument("--roaming", choices=["on", "off"], required=True)
    p.add_argument("--plmn", default="208-01", help="visited PLMN as MCC-MNC")
    p.add_argument("--via", choices=list(BASES), default="nef")
    p = sub.add_parser("multi")
    p.add_argument("--subscriber", type=int, required=True)
    p.add_argument("--reports", type=int, default=3)
    for name in ("retry", "unprojected", "raw-number"):
        sub.add_parser(name).add_argument("--subscriber", type=int, required=True)
    p = sub.add_parser("late")
    p.add_argument("--subscriber", type=int, required=True)
    p.add_argument("--hold-s", type=float, default=5.0)
    sub.add_parser("unknown")
    sub.add_parser("replay").add_argument("--event-id", required=True)
    args = parser.parse_args(argv)

    if args.cmd in ("raw-number", "replay"):
        from sim.kafka import kafka_config, load_env
        from sim.provisioning import KafkaPublisher, read_topic, replay

        load_env()
        try:
            config = kafka_config()
        except RuntimeError as e:
            print(f"config: {e}", file=sys.stderr)
            return 2
        publish = KafkaPublisher(config, topic=TOPIC)
        if args.cmd == "replay":
            try:
                sent = replay(publish, read_topic(config, topic=TOPIC), args.event_id, topic=TOPIC)
            except LookupError as e:
                print(f"failed: {e}", file=sys.stderr)
                return 1
        else:
            env = raw_number_envelope(args.subscriber, utc_now())
            partition, offset = publish(env["subject"]["msisdn_hash"].encode(), json.dumps(env).encode())
            sent = [{"envelope": env, "partition": partition, "offset": offset}]
        for s in sent:
            print(f"published event_id={s['envelope']['event_id']} topic={TOPIC} partition={s['partition']} "
                  f"offset={s['offset']}")
        return 0

    post = http_post(args.receiver)
    try:
        if args.cmd == "device-change":
            return _print(device_change(post, args.subscriber, args.via, args.association, args.external_id))
        if args.cmd == "roaming":
            mcc, _, mnc = args.plmn.partition("-")
            return _print(roaming(post, args.subscriber, args.roaming == "on", (mcc, mnc), args.via))
        if args.cmd == "multi":
            return _print(multi(post, args.subscriber, args.reports))
        if args.cmd == "retry":
            return _print(retry(post, args.subscriber))
        if args.cmd == "late":
            return _print(late(post, args.subscriber, args.hold_s))
        if args.cmd == "unprojected":
            return _print(unprojected(post, args.subscriber))
        return _print(unknown(post))
    except OSError as e:
        print(f"failed: receiver not reachable at {args.receiver} ({type(e).__name__}); start it with make receiver",
              file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
