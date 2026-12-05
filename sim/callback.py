"""HTTP callbacks from the simulated callback sources (exposure function, consent platform) to the receiver.

Standard library only. A post returns (status, X-Event-Ids, problem detail): the receiver answers 204 with the
envelopes' ids, or a problem body.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Callable

RECEIVER = "http://127.0.0.1:8500"  # make receiver

Post = Callable[[str, dict], tuple[int, list[str], str]]  # (path, body) -> (status, event ids, problem detail)


def http_post(base: str = RECEIVER, timeout_s: float = 30.0, environment: str | None = None) -> Post:
    """A client for the receiver. `environment` names the environment the source's events belong to (for instance the console's
    production estate events); none leaves it to the receiver's own."""
    headers = {"Content-Type": "application/json", **({"X-Environment": environment} if environment else {})}

    def post(path: str, body: dict) -> tuple[int, list[str], str]:
        req = urllib.request.Request(base.rstrip("/") + path, data=json.dumps(body).encode(), method="POST", headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as r:
                ids = r.headers.get("X-Event-Ids", "")
                return r.status, [i for i in ids.split(",") if i], ""
        except urllib.error.HTTPError as e:
            try:
                detail = json.loads(e.read()).get("detail", "")
            except ValueError:
                detail = ""
            return e.code, [], detail

    return post


def report_line(verb: str, what: str, status: int, ids: list[str], detail: str) -> str:
    tail = f" event_ids={','.join(ids)}" if ids else ""
    return f"{verb} {what} status={status}{tail}" + (f" detail={detail!r}" if detail else "")
