"""The caller's side of the token endpoint: what the console, the live checks and the agent fleet use
to call as a principal.

`TokenClient(client_id)` asks the gateway's `/oauth/token` for a token per (application, environment, purpose) with
the principal's secret (from `.demo/agents.json`), and reuses it until REFRESH_S before it expires. A refusal is a
`TokenUnavailable` with the endpoint's own words; nothing is retried behind the caller's back.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable

from services.answer import credentials

REFRESH_S = 60

Post = Callable[[str, dict], tuple[int, dict]]  # (url, json body) -> (status, json)


def post_json(url: str, body: dict, timeout_s: float = 10.0) -> tuple[int, dict]:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


class TokenUnavailable(Exception):
    """No token: no secret on this machine, or the token endpoint refused (its error and description)."""


class TokenClient:
    def __init__(self, client_id: str, base_url: Callable[[], str], post: Post = post_json,
                 secret: Callable[[], str | None] | None = None, clock: Callable[[], float] = time.time):
        self.client_id, self._base, self._post, self._clock = client_id, base_url, post, clock
        self._secret = secret or (lambda: credentials.secret_for(client_id))
        self._cache: dict[tuple, tuple[str, float, str]] = {}
        self._lock = threading.Lock()

    def token(self, application: str, environment: str, purpose: str) -> tuple[str, str]:
        """(access token, a label a screen may show instead of it): cached until REFRESH_S before expiry."""
        key = (application, environment, purpose)
        with self._lock:
            hit = self._cache.get(key)
            if hit and hit[1] - REFRESH_S > self._clock():
                return hit[0], hit[2]
        secret = self._secret()
        if not secret:
            raise TokenUnavailable(f"No secret for {self.client_id} on this machine: run make agents-env.")
        status, body = self._post(f"{self._base().rstrip('/')}/oauth/token",
                                  {"grant_type": "client_credentials", "client_id": self.client_id, "client_secret": secret,
                                   "application": application, "environment": environment, "scope": purpose})
        if status != 200 or "access_token" not in body:
            raise TokenUnavailable(f"The token endpoint refused {self.client_id}: {body.get('error', status)}"
                                   f"{': ' + body['error_description'] if body.get('error_description') else ''}")
        label = f"token, {self.client_id}"  # what a screen may show: whose token, never the token
        with self._lock:
            self._cache[key] = (body["access_token"], self._clock() + int(body.get("expires_in", 0)), label)
        return body["access_token"], label

    def headers(self, application: str, environment: str, purpose: str) -> dict:
        token, _ = self.token(application, environment, purpose)
        return {"Authorization": f"Bearer {token}", "X-Environment": environment}

    def forget(self) -> None:
        with self._lock:
            self._cache.clear()
