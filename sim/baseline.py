"""The initial sync's baseline: what the operator's systems already knew about the narrative numbers
when the gateway was switched on, so the fleet's calls return real values without a landing-tile click.

Offsets from the load's clock, so "recent" stays recent after a cold start. Entries carry `event_id`
(`baseline:<subscriber>:<family>:<n>`), `via` and the schema's required fields; `as_of.<family>` is the newest entry's
time. No `merge_time`: the pipeline merged nothing, so there is no lag to state and none is invented (source time is
sacred). Only the numbers in TABLE hold history; every other record keeps identifiers and the legal basis alone.

Triggered events (the landing tile, Run single event) add to this history through the pipelines as always; these
entries are initial state, never events, so the emission service (which needs a pre-image) sends nothing for them.

Public network codes (MCC-MNC) only; no real subscriber data.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sim.identity import subscriber_id

H = timedelta(hours=1)
D = timedelta(days=1)

# number → {"sim": [(age, channel)], "device": [age], "roaming": (roaming, (mcc, mnc) | None, age)}, oldest entry first
TABLE: dict[int, dict] = {
    1: {"sim": [(30 * D, "care_line")], "device": [12 * D], "roaming": (False, None, 2 * D)},       # standard false; the tile makes it true / retail
    2: {"sim": [(300 * H, "self_serve")], "roaming": (True, ("262", "01"), 3 * H)},                  # false at 240 h, true with maxAge 400
    3: {},                                                                                           # the empty answer (monitoredPeriod)
    6: {"sim": [(5 * H, "dealer")], "device": [5 * H], "roaming": (True, ("234", "10"), 1 * H)},     # SIM + device + roaming: the high-risk pattern
    7: {"sim": [(60 * D, "retail")], "device": [90 * D], "roaming": (False, None, 40 * D)},          # old history: all false
    8: {"sim": [(2 * D, "self_serve")], "roaming": (True, ("310", "260"), 8 * H)},                   # recent swap, roaming, no device change
}


def baseline(n: int, synced_at: datetime) -> dict:
    """The fields the initial sync adds to subscriber n's record: {} when the number has no history."""
    spec = TABLE.get(n)
    if not spec:
        return {}
    sid, out, as_of = subscriber_id(n), {}, {}
    if spec.get("sim"):
        out["sim_changes"] = [{"ts": synced_at - age, "channel": channel, "via": "provisioning",
                               "event_id": f"baseline:{sid}:sim_changes:{i}"} for i, (age, channel) in enumerate(spec["sim"], 1)]
    if spec.get("device"):
        out["device_changes"] = [{"ts": synced_at - age, "association_type": "IMEI", "via": "nef",
                                  "event_id": f"baseline:{sid}:device_changes:{i}"} for i, age in enumerate(spec["device"], 1)]
    for family in ("sim_changes", "device_changes"):
        if family in out:
            as_of[family] = max(e["ts"] for e in out[family])
    if spec.get("roaming"):
        on, plmn, age = spec["roaming"]
        ts = synced_at - age
        out["roaming"] = {"roaming": on, **({"plmn": {"mcc": plmn[0], "mnc": plmn[1]}} if plmn else {}), "as_of": ts,
                          "event_id": f"baseline:{sid}:roaming:1", "via": "nef"}
        as_of["roaming"] = ts
    return {**out, "as_of": as_of} if out else {}
