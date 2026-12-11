"""The session sweeper: a session past the end the layer granted is receipted with nobody
reading it.

Every SWEEP_S seconds the answer service looks for ACTIVE sessions whose `expires_at` has passed, oldest first, at most
BATCH a pass, and hands each to `Sessions.reconcile`: the layer is asked and decides, the gateway only records. The end is
the same conditional ACTIVE → ENDED a page read or a budget being wanted makes, so one receipt and one release come of it
whichever asks first, across replicas too. A layer that can't be reached leaves the session as it was; the next pass asks
again (the client's fail-fast makes the rest of a batch instant). Deterministic, no model on the path.

Shaped like readiness.Workspace: a daemon thread that never dies on an exception. `tick()` is one pass, called directly by
the tests with injected clocks.
"""

from __future__ import annotations

import sys
import threading

SWEEP_S = 30.0
BATCH = 20


class Sweeper:
    def __init__(self, service, every_s: float = SWEEP_S, batch: int = BATCH):
        self.service, self.every_s, self.batch = service, every_s, batch
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def tick(self) -> int:
        """One pass: the sessions ended by it (those the layer vouched for and this process ended)."""
        sessions = self.service.sessions
        due = list(sessions.db["sessions"].find({"state": "ACTIVE", "expires_at": {"$lte": self.service.clock()}})
                   .sort("expires_at", 1).limit(self.batch))  # bounded in the database (index state_expires)
        return sum(sessions.reconcile(s)["state"] != "ACTIVE" for s in due)

    def start(self) -> None:
        def loop():
            while not self._stop.is_set():
                try:
                    self.tick()
                except Exception as e:  # noqa: BLE001 — the next pass asks again; a pass never kills the loop
                    print(f"sweeper: {type(e).__name__}: {str(e)[:160]}", file=sys.stderr, flush=True)
                self._stop.wait(self.every_s)
        self._thread = threading.Thread(target=loop, name="answer-session-sweeper", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
