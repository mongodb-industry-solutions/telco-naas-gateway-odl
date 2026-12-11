"""The notification receiver: callback sources (HTTP) → Kafka, and the tokenisation point.

It stands in for the operator's integration layer. Two doors:
  POST /nef/notifications       the exposure function's T8 MonitoringNotification (3GPP TS 29.122; NEF 5G, SCEF 4G)
  POST /consent/notifications   the consent platform's webhook (our documented shape, DPV purposes)

For each body it validates against the source schema, resolves the subscriber, turns the number into
subject.msisdn_hash by the identity rule (TS 23.003 digits → E.164 → sha256) and drops it, and publishes one event
envelope per report, keyed by the hash. A notification is accepted whole or not at all: every report is checked
before the first is published. The answer is 204 No Content (what T8 expects), with the envelopes' ids in
X-Event-Ids; a rejected body gets 400 with RFC 7807 problem details, a broker failure 503 so the source
retries — and a retry is harmless, because every event_id is derived from the payload.

Every timestamp is a clock reading or the source's own: event_time is the report's eventTime (the same instant, in
UTC); received_time is this receiver's clock when the request arrived.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from datetime import datetime, timezone

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from jsonschema import Draft7Validator

from sim.envelope import ENVIRONMENTS, envelope_validator, utc_iso
from sim.identity import lookup_external_id, lookup_number, msisdn_hash, to_e164
from sim.kafka import REPO_ROOT

NEF_TOPIC = "nef.monitoring"
CONSENT_TOPIC = "consent.changes"
SCHEMA_VERSION = "1"

# The exposure functions this gateway subscribed with, by the base of their subscription links. A notification for a
# subscription on any other host is refused: the receiver accepts callbacks only for subscriptions it created.
EXPOSURE_FUNCTIONS = {
    "https://nef.sim.example/3gpp-monitoring-event/v1/": "nef",  # 5G
    "https://scef.sim.example/3gpp-monitoring-event/v1/": "scef",  # 4G
}
EVENT_TYPES = {"CHANGE_OF_IMSI_IMEI_ASSOCIATION": "device_change", "ROAMING_STATUS": "roaming_status"}

Publish = Callable[[str, bytes, bytes], tuple[int, int]]  # (topic, key, value) -> (partition, offset)
Clock = Callable[[], datetime]


def _validator(name: str) -> Draft7Validator:
    schema = json.loads((REPO_ROOT / "schemas" / f"{name}.schema.json").read_text(encoding="utf-8"))
    return Draft7Validator(schema, format_checker=Draft7Validator.FORMAT_CHECKER)


VALIDATORS = {name: _validator(name) for name in ("nef-monitoring-notification", "consent-change-notification",
                                                  "nef-monitoring-report", "consent-change-payload")}


class Rejected(ValueError):
    """The body can't be accepted; nothing from it is published."""

    def __init__(self, detail: str, param: str | None = None):
        super().__init__(detail)
        self.param = param


def check(schema: str, body) -> None:
    errors = sorted(VALIDATORS[schema].iter_errors(body), key=lambda e: list(e.absolute_path))
    if errors:
        e = errors[0]
        raise Rejected(e.message, "/" + "/".join(str(p) for p in e.absolute_path))


def instant(value: str) -> str:
    """The source's date-time as the same instant in UTC, millisecond precision (the store's)."""
    return utc_iso(datetime.fromisoformat(value.replace("Z", "+00:00")))


RAW_IDENTIFIERS = frozenset({"msisdn", "phoneNumber", "gpsi"})  # a report's raw subscriber identifiers


def subject(msisdn: str | None, external_id: str | None, where: str) -> dict:
    """subject.msisdn_hash (and subscriber_id when the directory knows it). The number goes no further."""
    if msisdn is not None:
        e164 = to_e164(msisdn)
        sid = lookup_number(e164)
    else:
        found = lookup_external_id(external_id or "")
        if found is None:
            raise Rejected(f"externalId {external_id!r} is not a subscriber this gateway monitors", where)
        sid, e164 = found
    return {"msisdn_hash": msisdn_hash(e164), **({"subscriber_id": sid} if sid else {})}


def nef_event_id(subscription: str, who: str, monitoring_type: str, event_time: str, index: int) -> str:
    """The event id: nef: + the first 16 hex of sha256(subscription, externalId or msisdn_hash, monitoringType, eventTime,
    report index), newline-joined, eventTime as the source sent it."""
    material = "\n".join([subscription, who, monitoring_type, event_time, str(index)])
    return "nef:" + hashlib.sha256(material.encode()).hexdigest()[:16]


def exposure_function(subscription: str) -> str:
    for base, source in EXPOSURE_FUNCTIONS.items():
        if subscription.startswith(base):
            return source
    raise Rejected("no subscription of this gateway's at that link", "/subscription")


def nef_envelopes(body, received: datetime, environment: str) -> list[dict]:
    check("nef-monitoring-notification", body)
    link = body["subscription"]
    source = exposure_function(link)
    out = []
    for i, report in enumerate(body["monitoringEventReports"]):
        where = f"/monitoringEventReports/{i}"
        subj = subject(report.get("msisdn"), report.get("externalId"), where)
        kept = {k: v for k, v in report.items() if k not in RAW_IDENTIFIERS}  # tokenised or dropped, never published
        mt = report["monitoringType"]
        out.append({
            "event_id": nef_event_id(link, report.get("externalId") or subj["msisdn_hash"], mt, report["eventTime"], i),
            "source": source,
            "event_type": EVENT_TYPES.get(mt, mt.lower()),
            "event_time": instant(report["eventTime"]),
            "received_time": utc_iso(received),
            "subject": subj,
            "environment": environment,
            "payload": {"subscription": link, "reportIndex": i, "report": kept},
            "schema_version": SCHEMA_VERSION,
        })
    return out


def consent_envelope(body, received: datetime, environment: str) -> dict:
    check("consent-change-notification", body)
    who = body["subject"]
    return {
        "event_id": f"consent:{body['eventId']}",
        "source": "consent",
        "event_type": "consent_change",
        "event_time": instant(body["eventTime"]),
        "received_time": utc_iso(received),
        "subject": subject(who.get("msisdn"), who.get("externalId"), "/subject"),
        "environment": environment,
        "payload": {k: v for k, v in body.items() if k != "subject"},
        "schema_version": SCHEMA_VERSION,
    }


def problem(status: int, title: str, detail: str, param: str | None = None) -> JSONResponse:
    body = {"type": "about:blank", "title": title, "status": status, "detail": detail}
    if param:
        body["invalidParams"] = [{"param": param, "reason": detail}]
    return JSONResponse(body, status_code=status, media_type="application/problem+json")


def create_app(publish: Publish, clock: Clock = lambda: datetime.now(timezone.utc), environment: str = "sandbox") -> FastAPI:
    if environment not in ENVIRONMENTS:
        raise ValueError(f"environment {environment!r} not in {ENVIRONMENTS}")
    app = FastAPI(title="Notification receiver", docs_url=None, redoc_url=None, openapi_url=None)
    envelope = envelope_validator()

    async def accept(request: Request, topic: str, build: Callable[[object, datetime, str], list[dict]],
                     payload_schema: str) -> Response:
        received = clock()
        try:
            body = json.loads(await request.body())
        except ValueError:
            return problem(400, "Bad Request", "the body is not JSON")
        # The source says which environment its event belongs to (X-Environment); without it, the receiver's own.
        stamped = request.headers.get("x-environment") or environment
        if stamped not in ENVIRONMENTS:
            return problem(400, "Bad Request", f"X-Environment {stamped!r} is not one of {', '.join(ENVIRONMENTS)}")
        try:
            envelopes = build(body, received, stamped)
            for env in envelopes:  # the receiver's own output, checked before anything leaves
                check(payload_schema, env["payload"])
                if list(envelope.iter_errors(env)):
                    raise RuntimeError(f"receiver built an invalid envelope for {env['event_id']}")
        except Rejected as e:
            return problem(400, "Bad Request", str(e), e.param)
        try:
            for env in envelopes:
                publish(topic, env["subject"]["msisdn_hash"].encode(), json.dumps(env).encode())
        except Exception as e:  # noqa: BLE001 — any broker failure: the source retries the whole notification
            return problem(503, "Service Unavailable", f"not published ({type(e).__name__}); retry the notification")
        return Response(status_code=204, headers={"X-Event-Ids": ",".join(env["event_id"] for env in envelopes)})

    @app.post("/nef/notifications")
    async def nef(request: Request) -> Response:
        return await accept(request, NEF_TOPIC, nef_envelopes, "nef-monitoring-report")

    @app.post("/consent/notifications")
    async def consent(request: Request) -> Response:
        return await accept(request, CONSENT_TOPIC, lambda b, r, e: [consent_envelope(b, r, e)], "consent-change-payload")

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "environment": environment, "topics": [NEF_TOPIC, CONSENT_TOPIC]}

    return app
