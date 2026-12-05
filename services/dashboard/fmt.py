"""Formatting for the data layer (frontend/lib/fmt.js mirrors it for the pages)."""


def age(ms) -> str:
    """Human-readable duration for watermark ages and objectives; '—' when unknown."""
    if ms is None:
        return "—"
    s = ms / 1000
    if s < 1:
        return f"{ms:.0f} ms"
    if s < 60:
        return f"{s:.1f} s"
    if s < 3600:
        return f"{s / 60:.0f} min"
    if s < 86400:
        return f"{s / 3600:.1f} h"
    return f"{s / 86400:.1f} d"
