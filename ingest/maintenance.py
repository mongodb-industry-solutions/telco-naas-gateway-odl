"""The shared maintenance documents and the pod's maintainer.

Two pods (staging and production) share one database, so they coordinate through two documents in `maintenance`
(schemas/maintenance.schema.json):
  activity  the last *user* action (a page load or a write through the console's /api/*), `at` only ever moving forward;
  lease     `idle` or `clearing`: one `findOneAndUpdate` takes it, so two clears can never overlap. Every pod's tick reads
            it: on `clearing` by another pod it stops its services, waits for `idle` (or an expired lease), and starts
            them again, so no change stream sees a collection renamed under it.

The `Maintainer` is what scripts/pod.py runs every tick: it pushes the activity stamp, takes a requested clear (the
console wrote `.demo/clear-request.json`), takes the idle clear when this pod is the runner (production's) and nothing
has happened for the threshold *since the last clear*, and follows another pod's lease. Everything outside the database
(files, the clock, the services, the reset child) is injected, so it runs on fakes in a test.
"""

from __future__ import annotations

import json
import os
import re
import socket
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
COLLECTION = "maintenance"
LEASE_ID, ACTIVITY_ID = "lease", "activity"
LEASE_TTL_S = 600  # a clear is minutes; an expired lease means the runner died, and the next clear resumes the reset
WAIT_FOR_PODS_S = 15  # three ticks: every other pod sees the lease and stops its services before the clear starts
PUSH_EVERY_S = 60
MARK = "__pre_"  # the reset's archive suffix marker (a test holds the two equal)
DEFAULT_GENERATIONS = 8


def now() -> datetime:
    return datetime.now(timezone.utc)


def aware(t: datetime | None) -> datetime | None:
    return t if t is None or t.tzinfo else t.replace(tzinfo=timezone.utc)


def iso(t: datetime | None) -> str | None:
    return t.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z") if t else None


# -- the pod's local files (the console backend and pod.py share one container) -------------------------------------------

def local_dir() -> Path:
    return Path(os.environ.get("AGW_POD_DIR") or REPO / ".demo")


def activity_file() -> Path:
    return local_dir() / "activity.json"


def request_file() -> Path:
    return local_dir() / "clear-request.json"


def environment_name() -> str:
    """Where this pod is, for the control's 'last activity on …': the pod's desk session, else the host."""
    return os.environ.get("AGW_DESK_SESSION") or socket.gethostname()


def pod_id() -> str:
    return f"{environment_name()}/{socket.gethostname()}"


def read_activity_file() -> datetime | None:
    try:
        return aware(datetime.fromisoformat(json.loads(activity_file().read_text(encoding="utf-8"))["at"]))
    except (OSError, ValueError, KeyError):
        return None


def archive_limit() -> int:
    return int(os.environ.get("AGW_ARCHIVE_GENERATIONS", DEFAULT_GENERATIONS))


# -- the documents ---------------------------------------------------------------------------------------------------------

def generations(db) -> set[str]:
    return {MARK + n.split(MARK, 1)[1] for n in db.list_collection_names() if MARK in n}


def read(db) -> tuple[dict, dict | None]:
    lease = db[COLLECTION].find_one({"_id": LEASE_ID}) or {"_id": LEASE_ID, "state": "idle"}
    return lease, db[COLLECTION].find_one({"_id": ACTIVITY_ID})


def clearing(lease: dict, at: datetime) -> bool:
    until = aware(lease.get("lease_until"))
    return lease.get("state") == "clearing" and until is not None and until > at


def push_activity(db, at: datetime, host: str) -> None:
    """The last user action, kept forward only: the first write inserts, a later one replaces, an earlier one changes nothing."""
    coll = db[COLLECTION]
    coll.update_one({"_id": ACTIVITY_ID}, {"$setOnInsert": {"at": at, "host": host}}, upsert=True)
    coll.update_one({"_id": ACTIVITY_ID, "at": {"$lt": at}}, {"$set": {"at": at, "host": host}})


def take(db, by: str, kind: str, at: datetime, ttl_s: int = LEASE_TTL_S) -> dict | None:
    """Take the lease: one atomic update, from `idle` or from an expired lease. None when another holds it."""
    from pymongo import ReturnDocument

    coll = db[COLLECTION]
    coll.update_one({"_id": LEASE_ID}, {"$setOnInsert": {"state": "idle", "by": None, "kind": None, "started_at": None,
                                                         "lease_until": None}}, upsert=True)
    return coll.find_one_and_update(
        {"_id": LEASE_ID, "$or": [{"state": "idle"}, {"lease_until": {"$lt": at}}]},
        {"$set": {"state": "clearing", "by": by, "kind": kind, "started_at": at, "lease_until": at + timedelta(seconds=ttl_s)}},
        return_document=ReturnDocument.AFTER)


def release(db, by: str, kind: str, result: str, reset_id: str | None, at: datetime) -> None:
    """Back to `idle`, with how it ended. Only the holder releases (a lease taken over after it expired is not undone)."""
    last = {"at": at, "result": result[:300], "kind": kind, **({"reset_id": reset_id} if reset_id else {})}
    db[COLLECTION].update_one({"_id": LEASE_ID, "by": by}, {"$set": {"state": "idle", "by": None, "lease_until": None, "last": last}})


def idle_due(lease: dict, activity: dict | None, at: datetime, threshold_s: float) -> bool:
    """The idle clear fires once: nothing for `threshold_s`, and a user action since the last clear ended."""
    if activity is None or clearing(lease, at):
        return False
    last_at = aware((lease.get("last") or {}).get("at"))
    seen = aware(activity["at"])
    return (at - seen).total_seconds() >= threshold_s and (last_at is None or seen > last_at)


# -- the pod's duty --------------------------------------------------------------------------------------------------------

class Maintainer:
    """One tick of the pod's maintenance duty. `run_clear()` runs `reset.py --clear` and returns (exit code, reset id,
    the output's tail); `stop` and `start` stop and start this pod's services (`start` returns the names not answering)."""

    def __init__(self, db, *, runner: bool, threshold_s: float, stop: Callable[[], None], start: Callable[[], list[str]],
                 run_clear: Callable[[], tuple[int, str | None, str]], set_state: Callable[[str], None],
                 warm_up: Callable[[], None] = lambda: None, clock: Callable[[], datetime] = now,
                 sleep: Callable[[float], None] = time.sleep, me: str | None = None, host: str | None = None,
                 wait_s: float = WAIT_FOR_PODS_S, say: Callable[[str], None] = print):
        self.db, self.runner, self.threshold_s = db, runner, threshold_s
        self.stop, self.start, self.run_clear, self.set_state, self.warm_up = stop, start, run_clear, set_state, warm_up
        self.clock, self.sleep, self.wait_s, self.say = clock, sleep, wait_s, say
        self.me, self.host = me or pod_id(), host or environment_name()
        self.paused = False
        self._pushed: datetime | None = None
        self._pushed_at: datetime | None = None
        self.not_answering: list[str] = []

    def push(self, at: datetime) -> None:
        if self._pushed_at is not None and (at - self._pushed_at).total_seconds() < PUSH_EVERY_S:
            return
        self._pushed_at = at
        seen = read_activity_file()
        if seen is not None and (self._pushed is None or seen > self._pushed):
            push_activity(self.db, seen, self.host)
            self._pushed = seen

    def tick(self) -> str | None:
        """What this tick did: 'clear' (a clear ran here), 'paused', 'resumed', or None."""
        at = self.clock()
        self.push(at)
        lease, activity = read(self.db)
        busy = clearing(lease, at)
        if busy and lease.get("by") != self.me:
            if not self.paused:
                self.say(f"maintenance: {lease.get('by')} is clearing the demo ({lease.get('kind')}); stopping this pod's services")
                self.paused = True
                self.set_state("maintenance")
                self.stop()
            return "paused"
        if self.paused:
            self.say("maintenance: the clear is over; starting this pod's services")
            self.paused = False
            self.not_answering = self.start()
            self.set_state("running")
            return "resumed"
        kind = "requested" if request_file().exists() else "idle" if self.runner and idle_due(lease, activity, at, self.threshold_s) else None
        return self.clear(kind, at) if kind else None

    def clear(self, kind: str, at: datetime) -> str | None:
        taken = take(self.db, self.me, kind, at)
        request_file().unlink(missing_ok=True)  # a request the lease refused is answered by the clear already running
        if taken is None:
            return None
        self.say(f"maintenance: clearing the demo ({kind}); the other pods stop their services first")
        self.set_state("maintenance")
        self.sleep(self.wait_s)
        self.stop()
        code, reset_id, tail = 1, None, ""
        try:
            code, reset_id, tail = self.run_clear()
        finally:
            result = "ok" if code == 0 else f"not done: {tail}".strip()
            release(self.db, self.me, kind, result, reset_id, self.clock())
            self.not_answering = self.start()
            self.warm_up()
            self.set_state("running")
        return "clear"


RESET_DONE = re.compile(r"reset (\d{14}) done")


def reset_id_of(output: str) -> str | None:
    found = RESET_DONE.findall(output)
    return found[-1] if found else None
