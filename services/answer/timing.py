"""Where an answer's time goes: the governance cost per call, measured on every call.

A caller sets `collect()` around one call; the answer path wraps its steps in `timed(name)`:
- `identity`: the token's signature and lifetime, the principal and application read (`auth.identify`);
- `grant`: the entitlement read (`entitlement.entitle`);
- `quota`: the principal's rate limit and the grant's quota, each one atomic update (`take_quota`);
- `receipt`: the receipt's validation and insert (`write_receipt`).
The REST answer carries them as `Server-Timing` (`identity;dur=…, grant;dur=…, quota;dur=…, receipt;dur=…,
gateway;dur=…`), an MCP result in `_meta.timings`. Outside `collect()` nothing is recorded.
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from contextvars import ContextVar

STEPS = ("identity", "grant", "quota", "receipt")
_current: ContextVar[dict | None] = ContextVar("agw_timing", default=None)


@contextmanager
def collect():
    """{step: ms} for the call made inside this block (one thread: set it where the call runs)."""
    found: dict = {}
    token = _current.set(found)
    try:
        yield found
    finally:
        _current.reset(token)


@contextmanager
def timed(step: str):
    t0 = time.perf_counter()
    try:
        yield
    finally:
        found = _current.get()
        if found is not None:
            found[step] = found.get(step, 0.0) + (time.perf_counter() - t0) * 1000


def header(found: dict, total_ms: float) -> str:
    parts = [f"{s};dur={found[s]:.1f}" for s in STEPS if s in found]
    return ", ".join([*parts, f"gateway;dur={total_ms:.1f}"])
