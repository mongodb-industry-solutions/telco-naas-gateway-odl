"""Fiber availability, the first request-time product (hidden, switched off by default): the gateway governs the call,
asks an external fiber-availability service (the system of record for fixed-access inventory) at the answer, and
projects its response. It stores the receipt, never the inventory.

The source call (the service's own route, validated against its published response model):
  GET {GEOHUB_URL}/api/ftth/availability?lat=&lng=&radius_m=
      Authorization: Bearer <a 60-minute session from POST /api/auth/login>, X-Dataset: telefonica, X-Trace-ID
The service issues no service tokens: the adapter signs in as its own user account (read from a local accounts file
when present) and signs in again on a 401. GEOHUB_URL says where the service is, never the code.

Transport: a 2 s timeout; one more attempt on a transport failure (no answer, a connection error, 502/503/504), never
on an answer. Every response is validated against the service's own model before anything is read from it: a response
that doesn't comply is transport FAILED, never a guess.

The answer (contracts/gateway/fiber-availability/v0/), through the product's allow-list: each wire property leaves
only if its registry field is in products.fields. The mapping is the draft contract's: simulated_available →
proximity_available, simulated_full → proximity_full, no_cto_in_radius → no_nearby_network, unknown →
indeterminate; an incomplete search is indeterminate (result INDETERMINATE), never a refusal. Occupied and total
ports, utilisation and the service's internal ids never leave.

A terminal's reference is opaque: an HMAC of the service's id under a gateway-held key. The terminal id is the
terminal's own coordinates, and the nearest terminal is within metres of the customer's address, so the raw id would
put the customer's location on the receipt and in the partner's hands (a location is personal data, as a number is).
A plain hash wouldn't do: the terminal set is largely public, so it could be reversed by hashing the public list. The
key is kept with the adapter's account in the local accounts file.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import cache

from jsonschema import Draft202012Validator

from sim.kafka import REPO_ROOT

DEFAULT_URL = "http://127.0.0.1:8660"  # a local default; GEOHUB_URL overrides it
DATASET = "telefonica"
TIMEOUT_S = 2.0
ATTEMPTS = 2
# After the source fails to answer (refused, reset, timed out), calls fail fast for this long instead of each trying
# again: a dead source must not queue the gateway's other calls behind it (each call would hold the sign-in lock for
# ~4 s on Windows, where a refused local connection takes ~2 s, and every call would slow down). After it, the next
# call asks the source again.
UNREACHABLE_S = 15.0
RETRY_STATUSES = (502, 503, 504)
STATUS = {"simulated_available": "proximity_available", "simulated_full": "proximity_full",
          "no_cto_in_radius": "no_nearby_network", "unknown": "indeterminate"}
# wire property → the registry field that lets it leave (products.fields is the allow-list)
WIRE = {"status": "LV:ftth.status", "nearestTerminal": "LV:ftth.nearest_terminal",
        "alternativeTerminal": "LV:ftth.alternative_terminal", "availablePorts": "LV:ftth.available_ports",
        "inventoryVersion": "LV:ftth.inventory_version", "asOf": "LV:ftth.as_of"}
FAMILY = "ftth_occupancy"
SCHEMA_PATH = REPO_ROOT / "contracts" / "geohub" / "v0" / "cto-availability.schema.json"

Http = Callable[[str, str, dict, bytes | None, float], tuple[int, bytes]]  # (method, url, headers, body, timeout) -> (status, body)


def base_url() -> str:
    return os.environ.get("GEOHUB_URL", DEFAULT_URL).rstrip("/")


def urllib_http(method: str, url: str, headers: dict, body: bytes | None, timeout_s: float) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read() or b""


STUB_REF_KEY = b"stub-and-ci-only: no real inventory behind it"  # the default key; a real source's refs need the account's key


def _accounts() -> dict:
    from ingest import demo_lock  # .demo through the git common directory, shared by every worktree

    try:
        return json.loads((demo_lock.demo_dir() / "geohub-accounts.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def ref_key() -> bytes:
    key = _accounts().get("ref_key")
    return key.encode() if key else STUB_REF_KEY


def terminal_ref(cto_id: str, key: bytes | None = None) -> str:
    """An opaque, stable reference for a terminal: never its id (the fork's id is its coordinates)."""
    return "T-" + hmac.new(key or ref_key(), str(cto_id).encode(), hashlib.sha256).hexdigest()[:16]


def stored_account() -> tuple[str, str]:
    """The adapter's account, from the local accounts file. Without one, a placeholder identity that a real service
    refuses, which the receipt then says."""
    acct = _accounts().get("adapter") or {}
    if acct.get("email") and acct.get("password"):
        return acct["email"], acct["password"]
    return "gateway-adapter@agw.example", "no-account-configured"


@cache
def _validator() -> Draft202012Validator:
    return Draft202012Validator(json.loads(SCHEMA_PATH.read_text(encoding="utf-8")))


def problems(doc) -> list[str]:
    """Where a response breaks the service's own CtoAvailability model; [] if it complies."""
    return [e.message for e in _validator().iter_errors(doc)]


@dataclass
class SourceResult:
    """The gateway's call to the system of record: what came back and how (the receipt's transport.source)."""
    state: str                       # RESPONDED · TIMEOUT · FAILED
    http_status: int | None = None
    latency_ms: int = 0
    attempts: int = 1
    error: str | None = None
    body: dict | None = None

    def receipt(self, dependency_id: str) -> dict:
        out = {"dependency_id": dependency_id, "state": self.state, "http_status": self.http_status,
               "latency_ms": self.latency_ms, "attempts": self.attempts}
        if self.error:
            out["error"] = self.error[:300]
        return out


class HubUnreachable(OSError):
    """The source failed to answer moments ago: this call fails fast instead of asking it again (UNREACHABLE_S)."""


@dataclass
class GeoHubClient:
    """One client per answer service: it holds the service session (60 minutes) and signs in again when refused."""
    url: Callable[[], str] = base_url
    http: Http = urllib_http
    account: Callable[[], tuple[str, str]] = stored_account
    ref_key: Callable[[], bytes] = ref_key  # the key terminal references are made with
    timeout_s: float = TIMEOUT_S
    clock: Callable[[], float] = time.monotonic
    _token: str | None = field(default=None, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _down_until: float = field(default=0.0, repr=False)

    def _login(self) -> str:
        email, password = self.account()
        status, raw = self.http("POST", self.url() + "/api/auth/login", {"Content-Type": "application/json"},
                                json.dumps({"email": email, "password": password}).encode(), self.timeout_s)
        if status != 200:
            raise PermissionError(f"the source refused the adapter's sign-in (HTTP {status})")
        token = json.loads(raw or b"{}").get("accessToken")
        if not token:
            raise PermissionError("the source's sign-in answered without an access token")
        return token

    def _token_now(self, renew: bool = False) -> str:
        with self._lock:
            if self._unreachable():  # failed while this call waited for the lock: don't sign in again behind it
                raise HubUnreachable(self._unreachable())
            if renew or self._token is None:
                self._token = self._login()
            return self._token

    def _unreachable(self) -> str | None:
        """Why the source isn't asked now (it failed to answer in the last UNREACHABLE_S seconds), or None."""
        left = self._down_until - self.clock()
        return f"the source didn't answer moments ago: not asked again for {left:.0f} s" if left > 0 else None

    def _failed(self, start: float, state: str, attempts: int, error: str) -> SourceResult:
        """A failure to answer at all: recorded, and the next calls fail fast for UNREACHABLE_S."""
        self._down_until = self.clock() + UNREACHABLE_S
        return self._done(start, state, None, attempts, error)

    def availability(self, lat: float, lng: float, radius_m: int, trace_id: str) -> SourceResult:
        query = urllib.parse.urlencode({"lat": lat, "lng": lng, "radius_m": radius_m})
        start, attempts, renewed = self.clock(), 0, False
        if why := self._unreachable():
            return self._done(start, "FAILED", None, 0, why)
        while True:
            attempts += 1
            try:
                headers = {"Authorization": f"Bearer {self._token_now()}", "X-Dataset": DATASET, "X-Trace-ID": trace_id,
                           "Accept": "application/json"}
                status, raw = self.http("GET", f"{self.url()}/api/ftth/availability?{query}", headers, None, self.timeout_s)
            except HubUnreachable as e:
                return self._done(start, "FAILED", None, attempts - 1, str(e))
            except (TimeoutError, socket.timeout) as e:
                if attempts < ATTEMPTS:
                    continue
                return self._failed(start, "TIMEOUT", attempts, f"no answer within {self.timeout_s:g} s ({type(e).__name__})")
            except PermissionError as e:
                return self._done(start, "FAILED", 401, attempts, str(e))
            except OSError as e:  # a connection refused or reset: the source isn't there
                if attempts < ATTEMPTS:
                    continue
                return self._failed(start, "FAILED", attempts, f"the source didn't answer: {type(e).__name__}")
            if status == 401 and not renewed:  # the session ended: sign in again, once
                renewed = True
                try:
                    self._token_now(renew=True)
                except PermissionError as e:
                    return self._done(start, "FAILED", 401, attempts, str(e))
                except OSError as e:
                    return self._done(start, "FAILED", None, attempts, f"the source didn't answer: {type(e).__name__}")
                continue
            if status in RETRY_STATUSES and attempts < ATTEMPTS:
                continue
            if status != 200:
                return self._done(start, "FAILED", status, attempts, f"the source answered HTTP {status}")
            try:
                doc = json.loads(raw)
            except ValueError:
                return self._done(start, "FAILED", status, attempts, "the source's answer isn't JSON")
            found = problems(doc)
            if found:
                return self._done(start, "FAILED", status, attempts, f"the source's answer doesn't comply with CtoAvailability: {found[0]}")
            return self._done(start, "RESPONDED", status, attempts, None, doc)

    def _done(self, start: float, state: str, status: int | None, attempts: int, error: str | None,
              body: dict | None = None) -> SourceResult:
        return SourceResult(state, status, max(0, round((self.clock() - start) * 1000)), attempts, error, body)


def provenance(doc: dict) -> dict | None:
    """The occupancy generation the answer was read from: the nearest terminal's, else the alternative's."""
    for key in ("nearest_cto", "alternative_cto"):
        prov = (doc.get(key) or {}).get("provenance")
        if prov:
            return prov
    return None


def generated_at(prov: dict | None) -> datetime | None:
    raw = (prov or {}).get("generated_at")
    if not raw:
        return None
    ts = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def state_of(doc: dict) -> str:
    """The gateway's answer state: indeterminate whenever the source's search wasn't complete."""
    return "indeterminate" if not doc.get("complete") else STATUS.get(doc.get("status"), "indeterminate")


def _terminal(cto: dict | None, ports: bool, key: bytes | None) -> dict | None:
    if not cto or not cto.get("cto_id") or cto.get("distance_m") is None:
        return None
    out = {"ref": terminal_ref(cto["cto_id"], key), "distanceM": round(float(cto["distance_m"]), 1)}
    if ports and cto.get("available_ports") is not None:
        out["availablePorts"] = int(cto["available_ports"])
    return out


def iso(ts: datetime) -> str:
    return ts.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def project(product: dict, doc: dict, receipt_id: str, key: bytes | None = None) -> dict:
    """The governed answer: the contract's shape, each property only if its field is in the product's allow-list."""
    allowed = set(product.get("fields") or [])
    ok = {wire for wire, fid in WIRE.items() if fid in allowed}
    ports = "availablePorts" in ok
    key_bytes = key
    body = {"status": state_of(doc), "radiusM": doc.get("searched_radius_m"), "complete": bool(doc.get("complete"))}
    for key, wire in (("nearest_cto", "nearestTerminal"), ("alternative_cto", "alternativeTerminal")):
        t = _terminal(doc.get(key), ports, key_bytes)
        if wire in ok and t:
            body[wire] = t
    prov = provenance(doc)
    if prov and "inventoryVersion" in ok:
        body["inventoryVersion"] = prov.get("generation")
    if (at := generated_at(prov)) and "asOf" in ok:
        body["asOf"] = iso(at)
    body["receiptRef"] = receipt_id
    return body
