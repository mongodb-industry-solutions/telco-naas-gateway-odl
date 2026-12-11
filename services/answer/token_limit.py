"""The token endpoint's rate limit.

Every attempt costs one scrypt, so a flood of requests would exhaust the answer service's CPU. A fixed one-minute
window counts attempts per client id and per address; over either limit the endpoint answers 429 with `Retry-After`
and an OAuth error body, before any scrypt and without writing a credential event (a flood must not fill the ledger).

Per replica (the counters live in the process). In a single-container pod every caller is 127.0.0.1, so the address limit is
the fleet's and the console's together: its default clears the fleet's peak.
Tunable: AGW_TOKEN_LIMIT_CLIENT (30), AGW_TOKEN_LIMIT_ADDRESS (300), AGW_TOKEN_LIMIT_WINDOW_S (60).
"""

from __future__ import annotations

import math
import os
import threading
import time
from collections.abc import Callable

PRUNE_AT = 10_000  # entries; the stale ones go when a map grows past this


class TokenLimiter:
    def __init__(self, per_client: int = 30, per_address: int = 300, window_s: float = 60.0,
                 clock: Callable[[], float] = time.monotonic):
        self.per_client, self.per_address, self.window_s, self._clock = per_client, per_address, window_s, clock
        self._clients: dict[str, tuple[float, int]] = {}
        self._addresses: dict[str, tuple[float, int]] = {}
        self._lock = threading.Lock()

    @classmethod
    def from_env(cls) -> "TokenLimiter":
        env = os.environ
        return cls(int(env.get("AGW_TOKEN_LIMIT_CLIENT", 30)), int(env.get("AGW_TOKEN_LIMIT_ADDRESS", 300)),
                   float(env.get("AGW_TOKEN_LIMIT_WINDOW_S", 60)))

    def _count(self, table: dict, key: str, now: float) -> tuple[int, float]:
        """The attempt's count in its window and when that window ends."""
        start, n = table.get(key, (now, 0))
        if now - start >= self.window_s:
            start, n = now, 0
        table[key] = (start, n + 1)
        if len(table) > PRUNE_AT:
            for k in [k for k, (s, _) in table.items() if now - s >= self.window_s]:
                del table[k]
        return n + 1, start + self.window_s

    def hit(self, client_id: str | None, address: str | None) -> int | None:
        """Count one attempt. None when it may go on; else the seconds to wait (the Retry-After)."""
        now = self._clock()
        with self._lock:
            c, c_end = self._count(self._clients, client_id or "(no client id)", now)
            a, a_end = self._count(self._addresses, address or "(no address)", now)
        over = [end for n, limit, end in ((c, self.per_client, c_end), (a, self.per_address, a_end)) if n > limit]
        return max(1, math.ceil(max(over) - now)) if over else None
