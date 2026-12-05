"""Estate scenarios that run: the console's only path that publishes anything, and never to the database.

An in-console module that publishes to Kafka **through the simulator**, the same door the
source system uses, so "the database is never written; scenarios publish to the source's topic" is a verifiable
sentence. Guards: sandbox or production (a production event is the live estate's, and its push is
billed), the SIM Swap story's applications only, the narrative set only (sub-000001 …
sub-000010, selectable in the Sandbox; Ana, sub-000001, by default), one run per scenario every RATE_S
seconds. a test fails if Kafka publishing
appears anywhere else in services/dashboard/.

Scenario 2 is a Product call: it runs through product_call.py, the console's only path to the answer service.
Scenario 3 lands the fact; fan-out to subscribed applications arrives with the emission service.

The Estate-event levers (`run_lever`) are the rest of the estate's events, each through its source's own door:
late, replay and unknown on the provisioning topic (Kafka, here); device change, roaming and the consent platform's
legal-basis changes through the receiver (RECEIVER_URL, the operator's integration layer, over HTTP). The console acts
as the simulators do (sim/nef.py, sim/consent.py; the consent platform keeps its versions in .demo/), never as the
gateway: nothing writes to the database. RECEIVER_URL is used here only (a test checks it).

The partner-callback lever (`PartnerCallback`) plays the partner's side of a push: it sets the simulated
partner sink's mode (SINK_URL, through sim.partner_sink.control), so the next callbacks fail with 504 and the emission
service's retries show. SINK_URL is used here only (a test checks it).
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable

from services.dashboard.data.workspace import SCENARIO_APPLICATIONS
from sim.identity import NARRATIVE, NARRATIVE_SUBSCRIBER, msisdn, msisdn_hash, subscriber_id

RATE_S = 10.0
LEVER_RATE_S = 5.0
ESTATE_ENVIRONMENTS = ("sandbox", "production")  # the environments an estate event may be stamped with
ESTATE_ENVIRONMENTS_SAID = "sandbox or production only"
RECEIVER_DEFAULT = "http://127.0.0.1:8500"  # make receiver; the demo launcher runs its own on :8510
SINK_DEFAULT = "http://127.0.0.1:8600"  # make sink; the demo launcher runs its own on :8610


def receiver_url() -> str:
    return os.environ.get("RECEIVER_URL", RECEIVER_DEFAULT).rstrip("/")


def sink_url() -> str:
    return os.environ.get("SINK_URL", SINK_DEFAULT).rstrip("/")
RUNNABLE = {1: "retail", 3: "dealer"}  # scenario -> provisioning channel
SUBSCRIBER = NARRATIVE_SUBSCRIBER  # Ana, the default
ANA_HASH = msisdn_hash(msisdn(SUBSCRIBER))
# The Sandbox's test subscribers: the narrative set, by id. Only Ana has a name in the story.
TEST_SUBSCRIBERS = {subscriber_id(n): n for n in NARRATIVE}


def test_subscribers() -> list[dict]:
    return [{"subscriber_id": sid, "label": f"{sid} · Ana" if n == SUBSCRIBER else sid,
             "href": f"/subscriber/{msisdn_hash(msisdn(n))}"} for sid, n in TEST_SUBSCRIBERS.items()]

Publish = Callable[[bytes, bytes], tuple[int, int]]


def kafka_publisher() -> Publish:
    from sim.kafka import kafka_config, load_env
    from sim.provisioning import KafkaPublisher

    load_env()
    publisher = KafkaPublisher(kafka_config())
    publisher.warm_up()  # connect before the first event's clock reading, as the harness does: lag is ingest's, not the handshake's
    return publisher


class ScenarioRunner:
    """Runs scenarios 1 and 3 by emitting one SIM change for a narrative-set subscriber through sim.provisioning.emit."""

    def __init__(self, publisher_factory: Callable[[], Publish] = kafka_publisher, clock: Callable[[], float] = time.monotonic):
        self._factory = publisher_factory
        self._publish: Publish | None = None
        self._clock = clock
        self._last: dict[int, float] = {}
        self._lock = threading.Lock()

    def run(self, n: int, application_id: str, environment: str, subscriber: str = subscriber_id(SUBSCRIBER)) -> dict:
        from sim.provisioning import emit

        if subscriber not in TEST_SUBSCRIBERS:
            return {"ok": False, "reason": "Scenarios run for the narrative set only (sub-000001 … sub-000010)."}
        if environment not in ESTATE_ENVIRONMENTS:
            return {"ok": False, "reason": f"Scenarios run in {ESTATE_ENVIRONMENTS_SAID}."}
        if application_id not in SCENARIO_APPLICATIONS:
            return {"ok": False, "reason": "This scenario belongs to the SIM Swap story's applications."}
        if n not in RUNNABLE:
            return {"ok": False, "reason": "This preset is a Product call: run it from the Product call tab."}
        with self._lock:
            now = self._clock()
            wait = RATE_S - (now - self._last.get(n, -RATE_S))
            if wait > 0:
                return {"ok": False, "reason": f"Just ran. Run again in {wait:.0f} s.", "retry_in_s": round(wait, 1)}
            self._last[n] = now
            if self._publish is None:
                self._publish = self._factory()
            publish = self._publish
        try:
            sent = emit(publish, TEST_SUBSCRIBERS[subscriber], RUNNABLE[n], environment=environment)[0]
        except Exception as e:  # a broker failure is shown, not raised
            with self._lock:
                self._last.pop(n, None)
            return {"ok": False, "reason": f"The provisioning topic did not accept the event: {e}"}
        env = sent["envelope"]
        return {"ok": True, "scenario": n, "channel": RUNNABLE[n], "event_id": env["event_id"], "event_time": env["event_time"],
                "topic": "provisioning.order-state", "partition": sent["partition"], "offset": sent["offset"],
                "subscriber_id": subscriber, "subscriber_hash": env["subject"]["msisdn_hash"]}


class LeverError(Exception):
    pass


def _sim_post(environment: str = "sandbox"):
    from sim.callback import http_post

    return http_post(receiver_url(), timeout_s=15, environment=environment)


def _sent(results: list[dict]) -> dict:
    """The simulators' callback results: every one must be a 204 from the receiver."""
    bad = [r for r in results if r["status"] != 204]
    if bad:
        raise LeverError(f"The receiver answered {bad[0]['status']}: {bad[0]['detail'] or 'refused'}.")
    return {"event_ids": [i for r in results for i in r["event_ids"]], "door": "receiver"}


def _republish_last(publish: Publish, subscriber_hash: str) -> dict:
    """The subscriber's last SIM change on the provisioning topic, re-published byte for byte."""
    import json

    from sim.kafka import kafka_config, load_env
    from sim.provisioning import read_topic

    load_env()
    last = None
    for key, value in read_topic(kafka_config()):
        try:
            env = json.loads(value)
        except (TypeError, ValueError):
            continue
        if (env.get("subject") or {}).get("msisdn_hash") == subscriber_hash:
            last = (key, value, env["event_id"])
    if last is None:
        raise LeverError("This subscriber has no SIM change on the topic yet: run a SIM swap first.")
    partition, offset = publish(last[0], last[1])
    return {"event_ids": [last[2]], "door": "provisioning.order-state", "offset": offset}


LATE_HOLD_S = 3.0  # the late lever: the older change is published this long after the newer one


def run_lever_with(lever: str, n: int, publish: Callable[[], Publish], post, sleep: Callable[[float], None] = time.sleep,
                   environment: str = "sandbox") -> dict:
    """One lever for subscriber n. `publish` gives the Kafka publisher (lazily); `post` the receiver client (made for the
    same `environment`: the events on both doors are stamped with it)."""
    from sim import consent, nef
    from sim.provisioning import forward, late, unknown

    if lever == "sim-swap-late":
        sent = late(publish(), n, hold_s=LATE_HOLD_S, sleep=sleep, environment=environment)
        return {"event_ids": [x["envelope"]["event_id"] for x in sent], "door": "provisioning.order-state"}
    if lever == "sim-swap-replay":
        return _republish_last(publish(), msisdn_hash(msisdn(n)))
    if lever == "unknown-subscriber":
        sent = unknown(publish(), environment=environment)
        return {"event_ids": [x["envelope"]["event_id"] for x in sent], "door": "provisioning.order-state"}
    if lever in ("forwarding-on", "forwarding-off"):
        sent = forward(publish(), n, ("unconditional",) if lever == "forwarding-on" else (), environment=environment)
        return {"event_ids": [x["envelope"]["event_id"] for x in sent], "door": "provisioning.order-state"}
    if lever == "device-change":
        return _sent(nef.device_change(post, n))
    if lever in ("roaming-on", "roaming-off"):
        return _sent(nef.roaming(post, n, lever == "roaming-on", ("208", "01")))
    if lever in ("consent-withdraw", "consent-grant", "consent-expire"):
        verb = lever.split("-", 1)[1]
        r = consent.change(post, consent.Platform(consent.state_path()), n, verb)
        out = _sent(r)
        return {**out, "version": r[0]["body"]["version"], "status": r[0]["body"]["status"]}
    raise LeverError(f"Unknown lever {lever!r}.")


class LeverRunner:
    """The Estate-event levers: the same guards as the scenarios, one run per lever every LEVER_RATE_S."""

    def __init__(self, publisher_factory: Callable[[], Publish] = kafka_publisher, post=None,
                 clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep):
        self._factory, self._post, self._clock, self._sleep = publisher_factory, post, clock, sleep
        self._publish: Publish | None = None
        self._last: dict[str, float] = {}
        self._lock = threading.Lock()

    def _publisher(self) -> Publish:
        with self._lock:
            if self._publish is None:
                self._publish = self._factory()
            return self._publish

    def run(self, lever: str, application_id: str, environment: str, subscriber: str = subscriber_id(SUBSCRIBER)) -> dict:
        from services.dashboard.data.workspace import LEVERS

        if lever not in {x["id"] for x in LEVERS}:
            return {"ok": False, "reason": f"Unknown lever {lever!r}."}
        if subscriber not in TEST_SUBSCRIBERS:
            return {"ok": False, "reason": "Levers run for the narrative set only (sub-000001 … sub-000010)."}
        if environment not in ESTATE_ENVIRONMENTS:
            return {"ok": False, "reason": f"Levers run in {ESTATE_ENVIRONMENTS_SAID}."}
        if application_id not in SCENARIO_APPLICATIONS:
            return {"ok": False, "reason": "Levers belong to the SIM Swap story's applications."}
        with self._lock:
            now = self._clock()
            wait = LEVER_RATE_S - (now - self._last.get(lever, -LEVER_RATE_S))
            if wait > 0:
                return {"ok": False, "reason": f"Just ran. Run again in {wait:.0f} s.", "retry_in_s": round(wait, 1)}
            self._last[lever] = now
        n = TEST_SUBSCRIBERS[subscriber]
        try:
            out = run_lever_with(lever, n, self._publisher, self._post or _sim_post(environment), self._sleep, environment)
        except (LeverError, LookupError) as e:
            with self._lock:
                self._last.pop(lever, None)
            return {"ok": False, "reason": str(e)}
        except OSError as e:
            with self._lock:
                self._last.pop(lever, None)
            return {"ok": False, "reason": f"The source's door didn't answer ({type(e).__name__}): is the receiver running at "
                                           f"{receiver_url()}? Nothing was sent."}
        except Exception as e:  # a broker failure is shown, not raised
            with self._lock:
                self._last.pop(lever, None)
            return {"ok": False, "reason": f"The topic did not accept the event: {e}"}
        return {"ok": True, "lever": lever, "subscriber_id": subscriber, "subscriber_hash": msisdn_hash(msisdn(n)), **out}


SINK_MODES = {  # the lever's three positions: (fail, times)
    "fail-twice": (504, 2),
    "fail": (504, None),
    "recover": (None, None),
}


class PartnerCallback:
    """The partner's callback, as the Sandbox's lever: fail the next two with 504, fail every one, or recover.
    Sandbox only, the SIM Swap story's applications; the sink is a simulator, so the lever writes nothing anywhere."""

    def __init__(self, control=None, status=None):
        from sim import partner_sink

        self._control = control or (lambda fail, times: partner_sink.control(sink_url(), fail, times))
        self._status = status or (lambda: partner_sink.status(sink_url()))

    def state(self) -> dict:
        try:
            s = self._status()
            return {"reachable": True, "url": sink_url(), "mode": s.get("mode"), "received": s.get("received")}
        except OSError:
            return {"reachable": False, "url": sink_url(), "mode": None, "received": None}

    def set(self, mode: str, application_id: str, environment: str) -> dict:
        if mode not in SINK_MODES:
            return {"ok": False, "reason": f"Unknown mode {mode!r}."}
        if environment != "sandbox":
            return {"ok": False, "reason": "The partner-callback lever runs in sandbox only."}
        if application_id not in SCENARIO_APPLICATIONS:
            return {"ok": False, "reason": "The partner-callback lever belongs to the SIM Swap story's applications."}
        fail, times = SINK_MODES[mode]
        try:
            out = self._control(fail, times)
        except OSError as e:
            return {"ok": False, "reason": f"The partner sink didn't answer ({type(e).__name__}) at {sink_url()}: is it running?"}
        return {"ok": True, "mode": out.get("mode"), "url": sink_url()}
