"""The landing page's text beside the scene and the slide (`/`, steps 1 and 2): `landing_text.json`, read on every request.

Edit the file and reload the page: no rebuild and no restart. The file maps a panel id (`opportunity`, `unified`,
`architecture`) to `{"heading": ..., "blocks": [...]}`, the blocks in the shape the page's own text uses (`{"p": [...]}`,
`{"ul": [...]}`, `{"cols": [[...], ...]}`, `{"rule": true}`; parts are strings, `{"text", "bold"}` or `{"text", "href"}`). A
panel not named here keeps its built-in text (`LANDING_TEXT`).
"""
from __future__ import annotations

import json
from pathlib import Path

TEXT = Path(__file__).with_name("landing_text.json")


def texts() -> dict:
    return json.loads(TEXT.read_text(encoding="utf-8"))
