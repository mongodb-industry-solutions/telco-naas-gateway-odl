"""Backend entry point for the console: `uvicorn backend.main:app`.

The console's FastAPI app is this backend. One Python project stays at the repo root, because
services/, sim/, ingest/ and harness/ share code (identity rule, envelope, Kafka config, deploy status), so this
file only assembles the app: the read-only database handle, the change-stream source for /events, and the
scenario runner (the console's only publishing path, services/dashboard/scenarios.py).

Run from the repo root:  uv run uvicorn backend.main:app --port 8000   (or `make dashboard`, which also starts
the Next.js front end). Needs MONGODB_URI_READONLY, MONGODB_DB and ASP_WORKSPACE_URI in the root .env.
"""

from sim.kafka import load_env

load_env()

from services.dashboard import live  # noqa: E402  (after load_env: the app reads its URIs at import)
from services.dashboard.app import create_app, readonly_db  # noqa: E402
from services.dashboard.feeds import Feeds  # noqa: E402

feeds = Feeds()
feeds.start_auto_resume()  # a paused feed resumes by itself after ten minutes (feeds.py)
app = create_app(readonly_db(), live_source=live.mongo_source(), feeds=feeds)
