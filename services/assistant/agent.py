"""The ledger assistant's loop: Claude through the Anthropic API, the ledger through the guarded MCP session.

A manual tool loop (the Anthropic SDK), so the guard sits on every call: the model asks for a tool, `Ledger.call`
completes and checks it, and the result (or the guard's refusal) goes back as the tool's result. At most MAX_ROUNDS
rounds of tools, then the model is asked to answer from what it has. The answer is text; the receipts it cites are
found in it by their ids and returned beside it (the console checks each exists before showing it).

The key is the reader's own (`ANTHROPIC_API_KEY` in .env), optionally with their `ANTHROPIC_BASE_URL`. A declined
question is reported as declined.
"""

from __future__ import annotations

import re
import time
from datetime import datetime, timezone

from services.assistant.config import Settings
from services.assistant.ledger import TOOLS, Ledger
from services.assistant.prompt import SYSTEM, turn

MAX_ROUNDS = 8
MAX_TOKENS = 16_000
EFFORT = "medium"
CITATION = re.compile(r"\brcpt-[0-9a-f]{20}\b")
EVENT = re.compile(r"\b(?:pev|cev)-[0-9a-f]{20}\b")


def client(settings: Settings):
    import anthropic

    return anthropic.AsyncAnthropic(api_key=settings["ANTHROPIC_API_KEY"], base_url=settings.values.get("ANTHROPIC_BASE_URL") or None,
                                    max_retries=2, timeout=120)


def citations(text: str) -> list[str]:
    return list(dict.fromkeys(CITATION.findall(text or "")))


async def ask(settings: Settings, question: str, page: str | None = None, now: datetime | None = None,
              ledger_factory=Ledger, llm=None) -> dict:
    """One question, answered from the ledger: {answer, citations, events, calls, rounds, model, ms, stop}."""
    t = time.monotonic()
    now = now or datetime.now(timezone.utc)
    llm = llm or client(settings)
    messages = [{"role": "user", "content": turn(question, page, now.date().isoformat())}]
    stop, text = None, ""
    async with ledger_factory(settings) as ledger:
        for rounds in range(1, MAX_ROUNDS + 2):
            last = rounds > MAX_ROUNDS
            response = await llm.messages.create(
                model=settings.model, max_tokens=MAX_TOKENS, system=SYSTEM, messages=messages,
                tools=TOOLS, tool_choice={"type": "none"} if last else {"type": "auto"},
                output_config={"effort": EFFORT}, cache_control={"type": "ephemeral"})
            stop = response.stop_reason
            messages.append({"role": "assistant", "content": response.content})
            if stop == "refusal":
                text = "The model declined to answer this question."
                break
            uses = [b for b in response.content if b.type == "tool_use"]
            if stop != "tool_use" or not uses:
                text = "\n".join(b.text for b in response.content if b.type == "text").strip()
                break
            results = []
            for use in uses:
                out, error = await ledger.call(use.name, dict(use.input or {}))
                results.append({"type": "tool_result", "tool_use_id": use.id, "content": out, **({"is_error": True} if error else {})})
            if rounds == MAX_ROUNDS:
                results.append({"type": "text", "text": "That was the last lookup: answer now from what you have read."})
            messages.append({"role": "user", "content": results})
        calls = ledger.calls
    return {"answer": text or "No answer came back.", "citations": citations(text), "events": list(dict.fromkeys(EVENT.findall(text))),
            "calls": calls, "rounds": rounds, "model": settings.model, "stop": stop,
            "ms": round((time.monotonic() - t) * 1000)}
