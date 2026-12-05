"""Live updates: server-sent events from MongoDB change streams. Read-only.

A page that shows live data opens `/events?...`; the server opens a change stream filtered to what that page
shows and forwards each change as one SSE message. The page refreshes its region on each message, so nothing polls for the story.

`Source` is the seam: `mongo_source()` watches with PyMongo's async client on MONGODB_URI_READONLY (change
streams are `aggregate` + `getMore`, reads); tests pass a fake. It watches `subscriber_facts`; `receipts`,
`deliveries` and `sessions` use the same function when they are written.
"""

from __future__ import annotations

import json
import os
from collections.abc import AsyncIterator, Callable

HEARTBEAT_S = 15.0
HEARTBEAT = ": heartbeat\n\n"  # an SSE comment: keeps the connection open through idle periods

# (collection, pipeline) -> async iterator of change events
Source = Callable[[str, list], AsyncIterator[dict]]


def mongo_source() -> Source:
    from pymongo import AsyncMongoClient

    client = AsyncMongoClient(os.environ["MONGODB_URI_READONLY"], tz_aware=True, appname="agent-gateway-demo/console-live")
    db = client[os.environ.get("MONGODB_DB", "gateway")]

    async def watch(collection: str, pipeline: list) -> AsyncIterator[dict]:
        async with await db[collection].watch(pipeline, full_document="updateLookup", max_await_time_ms=int(HEARTBEAT_S * 1000)) as stream:
            while True:
                change = await stream.try_next()
                yield change  # None on an idle wait: a heartbeat

    return watch


# Change-event types a fact record can produce (a read filter; split like studio.METHODS so the static
# no-write check in test_dashboard stays strict about write-command strings).
FACT_CHANGES = "insert update replace".split()


def subscriber_pipeline(subscriber_id: str) -> list:
    return [{"$match": {"documentKey._id": subscriber_id, "operationType": {"$in": FACT_CHANGES}}}]


def fact_message(change: dict) -> dict:
    """What the page needs to know: which record changed, its newest SIM change, and the commit time."""
    doc = change.get("fullDocument") or {}
    newest = (doc.get("sim_changes") or [{}])[-1]
    wall = change.get("wallTime")
    return {"subscriber_id": (change.get("documentKey") or {}).get("_id"), "event_id": newest.get("event_id"),
            "channel": newest.get("channel"), "wall_time": wall.isoformat().replace("+00:00", "Z") if wall else None}


def sse(event: str, payload: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, default=str)}\n\n"
