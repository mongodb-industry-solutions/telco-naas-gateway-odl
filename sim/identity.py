"""Identity rule for the simulated estate.

Numbers at the edge, hashes in the store. Subscriber n (1-based) is `sub-<n:06d>` with the
synthetic E.164 number +447700900<n-1:03d>, from Ofcom's drama range +447700900000–+447700900999,
which can never be a real number. msisdn_hash = sha256(E.164). The number is what a buyer sends in
a CAMARA request and what the UI shows; only the hash enters an envelope or a fact record.

sub-000001 … sub-000010 are the narrative set. Any ambient-traffic generator excludes them and
states its rates and mixes as assumptions (no public SIM-swap event dataset exists).
"""

from __future__ import annotations

import hashlib

ESTATE_SIZE = 1000  # the whole Ofcom drama range: one number per subscriber
NARRATIVE = range(1, 11)  # sub-000001 … sub-000010
NARRATIVE_SUBSCRIBER = 1  # runbook beat 1

# Outside the estate: a number from the North American 555-01xx block, also reserved for fiction.
UNKNOWN_SUBSCRIBER_ID = "sub-999999"
UNKNOWN_MSISDN = "+12025550199"


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _check(n: int) -> None:
    if not 1 <= n <= ESTATE_SIZE:
        raise ValueError(f"subscriber {n} outside the estate 1..{ESTATE_SIZE}")


def subscriber_id(n: int) -> str:
    _check(n)
    return f"sub-{n:06d}"


def msisdn(n: int) -> str:
    _check(n)
    return f"+447700900{n - 1:03d}"


def msisdn_hash(e164: str) -> str:
    return sha256(e164)


# The exposure function's pseudonymous identifier for a subscriber (TS 29.122 externalId, <local>@<domain>).
EXTERNAL_ID_DOMAIN = "gateway.sim"


def external_id(n: int) -> str:
    return f"{subscriber_id(n)}@{EXTERNAL_ID_DOMAIN}"


def to_e164(number: str) -> str:
    """A TS 23.003 MSISDN (digits, no +) or an E.164 string (+digits) as E.164: what the identity rule hashes."""
    digits = number[1:] if number.startswith("+") else number
    if not digits.isdigit():
        raise ValueError("not an MSISDN")
    return f"+{digits}"


def lookup_number(e164: str) -> str | None:
    """The simulated estate's directory: the subscriber id for an E.164 number, or None outside the estate."""
    prefix = "+447700900"
    if e164.startswith(prefix) and len(e164) == len(prefix) + 3 and e164[len(prefix):].isdigit():
        n = int(e164[len(prefix):]) + 1
        return subscriber_id(n) if 1 <= n <= ESTATE_SIZE else None
    return None


_NUMBER_BY_HASH: dict[str, str] = {}


def number_for_hash(h: str | None) -> str | None:
    """The synthetic estate's number for an msisdn_hash, or None outside the estate. The store holds hashes only (§4b); the estate is
    synthetic, so it can be mapped back: a demo's illustration of a subscription event's optional `data.phoneNumber`, never a number kept."""
    if not _NUMBER_BY_HASH:
        _NUMBER_BY_HASH.update({msisdn_hash(msisdn(n)): msisdn(n) for n in range(1, ESTATE_SIZE + 1)})
    return _NUMBER_BY_HASH.get(h or "")


def lookup_external_id(value: str) -> tuple[str, str] | None:
    """(subscriber id, E.164) for an externalId in the estate, or None: the directory an exposure function's AF keeps."""
    local, _, domain = value.partition("@")
    if domain != EXTERNAL_ID_DOMAIN or not local.startswith("sub-") or not local[4:].isdigit():
        return None
    n = int(local[4:])
    return (subscriber_id(n), msisdn(n)) if 1 <= n <= ESTATE_SIZE and local == subscriber_id(n) else None
