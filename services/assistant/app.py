"""The ledger assistant's door: a small HTTP service the console asks, one question at a time.

  GET  /health   {ok, ready, missing (names only), identity, model}
  POST /ask      {question, page?} -> the answer, its citations, the calls it made (refused ones included)

The console reaches it only through services/dashboard/assistant.py (ASSISTANT_URL), which checks each cited receipt
exists before showing it. Questions are answered one at a time (a lock): it's a presenter's tool, and each answer costs
model calls. Errors come back as {ok: false, reason}, never with a secret in them.
"""

from __future__ import annotations

import asyncio
import time

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from services.assistant import agent, guard
from services.assistant.config import Settings, load

MAX_QUESTION = 500
IDENTITY = {"name": guard.CONFIG_NAME, "says": "Reads the ledger as agw-ledger-assistant: read-only, narrowed in code "
                                              "to the gateway's ledger."}


def create_app(settings: Settings | None = None, ask=agent.ask) -> FastAPI:
    settings = settings or load()
    app = FastAPI(title="ledger assistant")
    lock = asyncio.Lock()

    @app.get("/health")
    def health():
        return {"ok": True, "ready": settings.ready, "missing": list(settings.missing), "identity": IDENTITY,
                "model": settings.model}

    @app.post("/ask")
    async def ask_route(request: Request):
        try:
            body = await request.json()
        except ValueError:
            return JSONResponse({"ok": False, "reason": "The request body isn't JSON."}, status_code=400)
        question = str((body or {}).get("question") or "").strip()
        if not question or len(question) > MAX_QUESTION:
            return JSONResponse({"ok": False, "reason": f"Ask a question of 1 to {MAX_QUESTION} characters."}, status_code=400)
        if not settings.ready:
            return JSONResponse({"ok": False, "reason": "The assistant isn't configured: .env is missing "
                                                        + ", ".join(settings.missing) + "."}, status_code=503)
        if lock.locked():
            return JSONResponse({"ok": False, "reason": "The assistant is answering another question."}, status_code=429)
        async with lock:
            t = time.monotonic()
            try:
                out = await ask(settings, question, (body or {}).get("page"))
            except Exception as e:  # noqa: BLE001 — the reason is shown, the secret never is (no value is in these)
                print(f"assistant: failed after {time.monotonic() - t:.1f} s: {type(e).__name__}: {e}", flush=True)
                return JSONResponse({"ok": False, "reason": f"The assistant couldn't answer: {type(e).__name__}."}, status_code=502)
        refused = sum(c["refused"] for c in out["calls"])
        print(f"assistant: answered in {out['ms'] / 1000:.1f} s, {len(out['calls'])} calls ({refused} refused by the guard), "
              f"{len(out['citations'])} receipts cited", flush=True)
        return {"ok": True, "question": question, "identity": IDENTITY, **out}

    return app
