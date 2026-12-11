"""The assistant's only data path: the hosted MongoDB MCP server, as `agw-ledger-assistant`, every
call through the code guard.

The model sees six read tools with the gateway's database and the connection filled in for it: `find`, `aggregate`,
`count`, `list-collections`, `collection-schema`, `collection-indexes`. Each call is completed with the connection and
the database, checked by `guard.checked` (refused calls never leave: the refusal is the tool's result, and a line on
stdout), then sent to the server. The server wraps documents as untrusted data; they come back to the model as they
are. Every call is recorded for the answer: the tool, the collection, refused or not, how long it took.
"""

from __future__ import annotations

import json
import time
from contextlib import AsyncExitStack

from services.assistant import guard
from services.assistant.config import Settings

MCP_URL = "https://mcp.mongodb.com"
TOKEN_URL = "https://cloud.mongodb.com/api/oauth/token"
RESULT_CHARS = 40_000  # a result longer than this is cut, and the model is told so
FIND_LIMIT = 50
COLLECTION = {"type": "string", "enum": sorted(guard.COLLECTIONS),
              "description": "One of the gateway ledger's collections."}

TOOLS = [
    {"name": "find", "description": "Find documents in one of the ledger's collections (at most 50; use projection to keep "
                                    "results small). Dates in filters as {\"$date\": \"2026-11-01T00:00:00Z\"}.",
     "input_schema": {"type": "object", "properties": {
         "collection": COLLECTION, "filter": {"type": "object"}, "projection": {"type": "object"},
         "sort": {"type": "object"}, "limit": {"type": "integer", "minimum": 1, "maximum": FIND_LIMIT}},
         "required": ["collection"]}},
    {"name": "aggregate", "description": "Run an aggregation pipeline on one of the ledger's collections, for totals and "
                                         "groupings. Read-only stages only; writes ($out, $merge) are refused.",
     "input_schema": {"type": "object", "properties": {
         "collection": COLLECTION, "pipeline": {"type": "array", "items": {"type": "object"}}},
         "required": ["collection", "pipeline"]}},
    {"name": "count", "description": "Count the documents in one of the ledger's collections that match a query.",
     "input_schema": {"type": "object", "properties": {"collection": COLLECTION, "query": {"type": "object"}},
                      "required": ["collection"]}},
    {"name": "list-collections", "description": "The ledger's collections.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "collection-schema", "description": "The inferred shape of one of the ledger's collections.",
     "input_schema": {"type": "object", "properties": {"collection": COLLECTION}, "required": ["collection"]}},
    {"name": "collection-indexes", "description": "The indexes on one of the ledger's collections.",
     "input_schema": {"type": "object", "properties": {"collection": COLLECTION}, "required": ["collection"]}},
]


class Ledger:
    """One MCP session for one question: a token, the connection to gateway-demo, then guarded calls."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.project = settings["ATLAS_GROUP_ID"]
        self.calls: list[dict] = []
        self._stack = AsyncExitStack()
        self._client = None
        self._connection: str | None = None

    async def __aenter__(self) -> Ledger:
        import httpx2
        from mcp import Client
        from mcp.client.streamable_http import streamable_http_client

        bearer = await token(self.settings["ATLAS_MCP_CLIENT_ID"], self.settings["ATLAS_MCP_CLIENT_SECRET"])
        http = await self._stack.enter_async_context(httpx2.AsyncClient(headers={"Authorization": f"Bearer {bearer}"}, timeout=60))
        self._client = await self._stack.enter_async_context(Client(streamable_http_client(MCP_URL, http_client=http)))
        args = {"projectId": self.project, "clusterName": guard.cluster()}
        if reason := guard.checked(guard.CONNECT, args, self.project):
            raise RuntimeError(f"the guard refused the assistant's own connection: {reason}")
        r = await self._client.call_tool(guard.CONNECT, args)
        text = " ".join(getattr(x, "text", "") for x in r.content or [])
        if r.is_error or not (handle := connection_from(text)):
            raise RuntimeError(f"couldn't connect to {guard.cluster()}: {text[:200]}")
        self._connection = handle
        return self

    async def __aexit__(self, *exc) -> None:
        await self._stack.aclose()

    async def call(self, name: str, tool_input: dict) -> tuple[str, bool]:
        """A tool call from the model: (the result for the model, is_error). Refused calls are never sent."""
        t = time.monotonic()
        args = complete(name, tool_input, self._connection)
        record = {"tool": name, "collection": tool_input.get("collection"), "refused": False}
        if reason := guard.checked(name, args, self.project):
            self.calls.append({**record, "refused": True, "reason": reason, "ms": 0})
            return guard.refusal(reason), True
        try:
            r = await self._client.call_tool(name, args)
            text = " ".join(getattr(x, "text", "") for x in r.content or [])
            error = bool(r.is_error)
        except Exception as e:  # noqa: BLE001 — the model is told, and can try another way
            text, error = f"The call failed: {type(e).__name__}: {e}", True
        if len(text) > RESULT_CHARS:
            text = text[:RESULT_CHARS] + f"\n[cut at {RESULT_CHARS} characters: narrow the query or project fewer fields]"
        self.calls.append({**record, "error": error, "ms": round((time.monotonic() - t) * 1000)})
        return text, error


def complete(name: str, tool_input: dict, connection: str | None) -> dict:
    """The model's input with what it never chooses: the connection and the gateway's database."""
    args = {k: v for k, v in tool_input.items() if k not in ("connectionId", "database")}
    if name == "find":
        args["limit"] = min(int(args.get("limit") or 20), FIND_LIMIT)
    return {**args, "connectionId": connection, "database": guard.database()}


def connection_from(text: str) -> str | None:
    import re

    if m := re.search(r'connectionId is "([^"]+)"', text or ""):
        return m.group(1)
    try:
        return json.loads(text).get("connectionId")
    except (ValueError, AttributeError):
        return None


async def token(client_id: str, secret: str) -> str:
    import base64

    import httpx2

    headers = {"Accept": "application/json",
               "Authorization": "Basic " + base64.b64encode(f"{client_id}:{secret}".encode()).decode()}
    async with httpx2.AsyncClient(timeout=30) as h:
        r = await h.post(TOKEN_URL, data={"grant_type": "client_credentials"}, headers=headers)
    if r.status_code != 200:
        raise RuntimeError(f"the token endpoint answered {r.status_code}")  # never its body: it may echo the client id
    return r.json()["access_token"]
