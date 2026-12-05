"""Wait until local services answer (a stand-in for curl in scripts and build loops).

Usage (from the repo root):
  uv run python scripts/wait_up.py http://localhost:3000/studio http://localhost:8000/health [--timeout 180]

Polls each URL until it answers 2xx, or the timeout passes. Local addresses only (localhost, 127.0.0.1, ::1): it is a
readiness probe, never a way to reach anything outside the machine, so it doesn't need the egress glance curl gets.
Prints one line per URL. Exit codes: 0 all up · 1 timed out · 2 a URL that isn't local.
"""

from __future__ import annotations

import argparse
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

LOCAL = {"localhost", "127.0.0.1", "::1"}


def is_local(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme in ("http", "https") and parts.hostname in LOCAL


def answers(url: str, timeout_s: float = 5) -> int | None:
    """The HTTP status, or None when nothing answers."""
    try:
        with urllib.request.urlopen(url, timeout=timeout_s) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except (urllib.error.URLError, OSError):
        return None


def main(argv: list[str] | None = None, sleep=time.sleep, clock=time.monotonic) -> int:
    parser = argparse.ArgumentParser(prog="wait_up", description=__doc__.splitlines()[0])
    parser.add_argument("urls", nargs="+")
    parser.add_argument("--timeout", type=float, default=180)
    args = parser.parse_args(argv)
    foreign = [u for u in args.urls if not is_local(u)]
    if foreign:
        print(f"refused: not a local address: {', '.join(foreign)}", file=sys.stderr)
        return 2
    deadline = clock() + args.timeout
    pending = list(args.urls)
    while pending:
        for url in list(pending):
            status = answers(url)
            if status is not None and 200 <= status < 300:
                print(f"up {status} {url}", flush=True)
                pending.remove(url)
        if pending and clock() >= deadline:
            for url in pending:
                print(f"timed out {url}", flush=True)
            return 1
        if pending:
            sleep(2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
