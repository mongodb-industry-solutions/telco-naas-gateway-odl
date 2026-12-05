"""A lock file other tooling may hold while a presentation environment runs: while it is held, nothing else stops or
replaces the shared stream processor.

The lock is `.demo/lock.json` in the main checkout, found through git's common directory, so every worktree and
checkout of this clone reads the same file. It holds the owner's pid, the processes the owner started, the ref and
commit it serves, and when it started. A lock whose owner has exited is stale: it no longer blocks anything.
"""

from __future__ import annotations

import json
import os
import subprocess
from functools import cache
from pathlib import Path

from sim.kafka import REPO_ROOT

NO_WINDOW = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW: the panel has no console, so git would flash one


@cache  # asked once per process: the panel reads the lock every few seconds
def demo_dir() -> Path:
    """`.demo/` beside the main checkout's `.git`, whichever checkout or worktree asks."""
    try:
        common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=REPO_ROOT,
                                capture_output=True, text=True, check=True, creationflags=NO_WINDOW).stdout.strip()
        return Path(common).parent / ".demo"
    except (OSError, subprocess.CalledProcessError):
        return REPO_ROOT / ".demo"


def lock_path() -> Path:
    return demo_dir() / "lock.json"


def read() -> dict | None:
    try:
        return json.loads(lock_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write(lock: dict) -> None:
    path = lock_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(lock, indent=2), encoding="utf-8")
    tmp.replace(path)


def clear() -> None:
    lock_path().unlink(missing_ok=True)


def alive(pid: int | None) -> bool:
    if not pid:
        return False
    if os.name == "nt":  # os.kill(pid, 0) would terminate the process on Windows
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            return bool(kernel32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(int(pid), 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def live() -> dict | None:
    """The lock, if a demo is running now (its owner is alive); None otherwise."""
    lock = read()
    return lock if lock and alive(lock.get("pid")) else None


def refusal(action: str) -> str | None:
    """Why `action` must not run now, or None. For anything that would stop or replace the shared processor."""
    lock = live()
    if not lock:
        return None
    return (f"refusing to {action}: a demo environment is running (ref {lock.get('ref')} @ {lock.get('commit')}, "
            f"since {lock.get('started_at')}, owner pid {lock.get('pid')}; {lock_path()}). Stop its owner or "
            f"remove the lock file, or pass --force if you mean to cut it.")
