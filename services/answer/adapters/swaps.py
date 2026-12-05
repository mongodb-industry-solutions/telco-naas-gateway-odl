"""SIM Swap and Device Swap: one meaning, two families. `check` is "a change within maxAge hours";
`retrieve-date` is "the latest change", or null with the period watched when there was none (limited monitoring).

SIM Swap reads `sim_changes` (provisioning); Device Swap reads `device_changes` (the exposure function's IMSI-IMEI
association reports). Both windows are 2,400 h, the specs' maxAge maximum, so `monitoredPeriod` is
100 days. Returns the CAMARA body and the entry the answer is about (an extension field reads its attributes).
"""

from __future__ import annotations

from datetime import datetime, timedelta

from services.answer.adapters.values import entries, utc, wire

MONITORED_DAYS = 100  # the windows, 2,400 h

LATEST = {"sim_changes": "latestSimChange", "device_changes": "latestDeviceChange"}


def project(family: str, operation: str, record: dict, max_age_h: int | None, now: datetime) -> tuple[dict, dict | None]:
    changes = entries(record, family)
    if operation == "check":
        within = [c for c in changes if utc(c["ts"]) >= now - timedelta(hours=max_age_h)]
        return {"swapped": bool(within)}, (within[-1] if within else None)
    latest = changes[-1] if changes else None
    body = {LATEST[family]: wire(latest["ts"]) if latest else None}
    if latest is None:
        body["monitoredPeriod"] = MONITORED_DAYS  # limited monitoring: null, and the period watched
    return body, latest
