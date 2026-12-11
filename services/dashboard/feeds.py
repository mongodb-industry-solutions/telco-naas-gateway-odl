"""The Sandbox's readiness levers: pause and resume one source feed, so readiness can be shown, not described.

  provisioning feed   sim-change        the facts' currency: standard answers (best effort), the fraud app's premium
                                        answers marked STALE, Payments Authorisation's premium refuses (its choice)
  consent feed        consent-changes   the subscriber's protection: every product refuses with 503 UNAVAILABLE
                                        until the gateway can vouch the legal basis is still in force

This module is the console's only power over the processors: it runs `ingest.deploy stop --force` /
`deploy` for one processor, as a subprocess (mongosh against the stream processing workspace; never a database
write from the console). a test fails if anything else in services/dashboard/ invokes ingest.deploy,
as the Kafka guard confines publishing to scenarios.py.

Safeguards: while a demo environment runs, only the demo's own console may pull a lever (the launcher sets
AGW_DEMO_CONSOLE): the demo is the one asking, so --force is right there and nowhere else. A paused feed resumes by
itself after AUTO_RESUME_S, so a forgotten lever never leaves a feed down; the pause is kept in .demo/feeds.json, so
the banner survives a console restart and the launcher's Set-up and Clear tidy it. Events published while a feed is
paused wait on its topic and land, in order, on resume.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ingest import demo_lock

AUTO_RESUME_S = 600  # ten minutes
TICK_S = 15
FEEDS = {
    "provisioning": {"processor": "sim-change", "dependency_id": "prov-orders", "label": "Provisioning feed"},
    "consent": {"processor": "consent-changes", "dependency_id": "consent-platform", "label": "Consent feed"},
}
REPO = Path(__file__).resolve().parents[2]

Run = Callable[[list[str]], tuple[int, str]]
HOSTED_REFUSAL = "The feed levers run on the laptop demo."


def hosted() -> bool:
    """A hosted pod (AGW_HOSTED=1): no mongosh in the image, and in a hosted workspace one lever would stop the
    processor under every presenter. The levers refuse; nothing is run."""
    return os.environ.get("AGW_HOSTED") == "1"


def run_deploy(args: list[str]) -> tuple[int, str]:
    """`python -m ingest.deploy <args>` from this checkout: (exit code, output). No window on Windows."""
    out = subprocess.run([sys.executable, "-m", "ingest.deploy", *args], cwd=REPO, capture_output=True, text=True,
                         encoding="utf-8", errors="replace", creationflags=demo_lock.NO_WINDOW, timeout=180)
    return out.returncode, (out.stdout + out.stderr).strip()


def state_path() -> Path:
    return demo_lock.demo_dir() / "feeds.json"


def iso(ts: datetime) -> str:
    return ts.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


class Feeds:
    def __init__(self, run: Run = run_deploy, clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
                 path: Path | None = None):
        self._run, self._clock, self._path = run, clock, path
        self._lock = threading.Lock()
        self._stop = threading.Event()

    @property
    def path(self) -> Path:
        if self._path is None:
            self._path = state_path()  # once: demo_dir() asks git, and the banner polls
        return self._path

    def _read(self) -> dict:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _write(self, state: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if state:
            self.path.write_text(json.dumps(state, indent=2), encoding="utf-8")
        else:
            self.path.unlink(missing_ok=True)

    def status(self) -> dict:
        state = self._read()
        return {name: {"feed": name, "label": f["label"], "processor": f["processor"], "dependency_id": f["dependency_id"],
                       "paused": name in state, **state.get(name, {})} for name, f in FEEDS.items()}

    def refusal(self) -> str | None:
        if hosted():
            return HOSTED_REFUSAL
        if demo_lock.live() and os.environ.get("AGW_DEMO_CONSOLE") != "1":
            return "A demo environment is running; only its own console may pause a feed."
        return None

    def pause(self, feed: str) -> dict:
        if feed not in FEEDS:
            return {"ok": False, "reason": f"Unknown feed {feed!r}."}
        if reason := self.refusal():
            return {"ok": False, "reason": reason}
        with self._lock:
            if feed in self._read():
                return {"ok": True, "already": True, **self.status()[feed]}
            code, out = self._run(["stop", "--processor", FEEDS[feed]["processor"], "--force"])
            if code != 0:
                return {"ok": False, "reason": f"The processor didn't stop: {out[-200:]}"}
            now = self._clock()
            state = self._read()
            state[feed] = {"paused_at": iso(now), "resume_at": iso(now + timedelta(seconds=AUTO_RESUME_S))}
            self._write(state)
        return {"ok": True, **self.status()[feed]}

    def resume(self, feed: str, automatic: bool = False) -> dict:
        if feed not in FEEDS:
            return {"ok": False, "reason": f"Unknown feed {feed!r}."}
        if not automatic and (reason := self.refusal()):
            return {"ok": False, "reason": reason}
        with self._lock:
            code, out = self._run(["deploy", "--processor", FEEDS[feed]["processor"]])
            if code != 0:
                return {"ok": False, "reason": f"The processor didn't start: {out[-200:]}"}
            state = self._read()
            state.pop(feed, None)
            self._write(state)
        return {"ok": True, "automatic": automatic, **self.status()[feed]}

    def tick(self) -> list[str]:
        """Resume every feed whose ten minutes are up; returns the feeds resumed. Only a console that may pull the
        levers resumes them: while a demo runs, the dev console leaves the demo's pauses to the demo's console."""
        if self.refusal():
            return []
        now, resumed = iso(self._clock()), []
        for feed, entry in self._read().items():
            if entry.get("resume_at") and entry["resume_at"] <= now and self.resume(feed, automatic=True).get("ok"):
                resumed.append(feed)
        return resumed

    def start_auto_resume(self) -> None:
        def loop():
            while not self._stop.wait(TICK_S):
                try:
                    self.tick()
                except Exception:  # noqa: BLE001 — retried on the next tick; the banner still shows the pause
                    pass
        threading.Thread(target=loop, name="feeds-auto-resume", daemon=True).start()

    def stop_auto_resume(self) -> None:
        self._stop.set()
