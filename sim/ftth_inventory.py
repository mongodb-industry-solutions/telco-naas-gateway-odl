"""Synthetic FTTH inventory (fiber availability): the data behind the fiber-availability locations.

A real operator's FTTH inventory (tens of millions of GPON ports) is not public, so the fiber-availability product reads a
synthetic set generated here. It is written as CSV, one row per GPON port:

  NETWORK;SCHEMA_ORIGIN;CNL;STATE_OR_PROVINCE;CNL_NAME;LAT;LONG;SPLITTER_1L_ACRONYM;GPON_TERMINAL_TYPE;PORT_CAPABILITY

and an importer aggregates rows by coordinate into one document per CTO (`ports` = rows at that point).

Geography is public: IBGE municipality shapes and populations (`sp_municipalities_all.geojson` and
`mun_population.json`, in the folder given as `--data`). Everything else is an assumption, stated here:
- the 12 most populous municipalities of São Paulo state, one CTO per 600 residents: about a
  tenth of the real network's density, to keep the set small on a shared cluster;
- CTOs clustered towards each city's centre (70 % around the centroid, 30 % anywhere in the municipality), so the
  outskirts have gaps and "no CTO in radius" is a real answer;
- 65 % 16-port and 33 % 8-port CTOs, 1 % TO and 1 % UNKNOWN terminals (TO ≈ 1 % of points);
  80 % GPON, 20 % DUAL ports; first-level splitter 1x16 or 1x8 to match;
- CNL: the IBGE municipality code stands in for Anatel's CNL locality code (the CNL table is not used here);
- NETWORK = SYNTHETIC and SCHEMA_ORIGIN = agw-synthetic-v1 on every row, so every CTO document says what it is.

Deterministic: the same seed writes the same file. No person, address or subscriber appears in it.

  uv run python -m sim.ftth_inventory --data <folder with the municipality files> --out .demo/ftth-synthetic.csv
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

HEADER = ["NETWORK", "SCHEMA_ORIGIN", "CNL", "STATE_OR_PROVINCE", "CNL_NAME", "LAT", "LONG", "SPLITTER_1L_ACRONYM",
          "GPON_TERMINAL_TYPE", "PORT_CAPABILITY"]
SEED = 42
CITIES = 12
RESIDENTS_PER_CTO = 600
CENTRAL_SHARE = 0.7
NETWORK, ORIGIN = "SYNTHETIC", "agw-synthetic-v1"


def rings(geometry: dict) -> list[list[list[float]]]:
    """Outer rings of a Polygon or MultiPolygon (holes ignored: municipalities have none that matter here)."""
    if geometry["type"] == "Polygon":
        return [geometry["coordinates"][0]]
    return [poly[0] for poly in geometry["coordinates"]]


def inside(x: float, y: float, ring: list[list[float]]) -> bool:
    hit = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            hit = not hit
    return hit


def municipalities(data: Path, n: int = CITIES) -> list[dict]:
    shapes = json.loads((data / "sp_municipalities_all.geojson").read_text(encoding="utf-8"))["features"]
    population = json.loads((data / "mun_population.json").read_text(encoding="utf-8"))
    out = [{"code": f["properties"]["id"], "name": f["properties"]["name"], "rings": rings(f["geometry"]),
            "population": int(population.get(f["properties"]["id"], 0))} for f in shapes]
    return sorted(out, key=lambda m: -m["population"])[:n]


def points(city: dict, count: int, rng: random.Random) -> list[tuple[float, float]]:
    xs = [p[0] for r in city["rings"] for p in r]
    ys = [p[1] for r in city["rings"] for p in r]
    box = (min(xs), min(ys), max(xs), max(ys))
    cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
    sx, sy = (box[2] - box[0]) / 8, (box[3] - box[1]) / 8
    seen: set[tuple[float, float]] = set()
    while len(seen) < count:
        if rng.random() < CENTRAL_SHARE:
            x, y = rng.gauss(cx, sx), rng.gauss(cy, sy)
        else:
            x, y = rng.uniform(box[0], box[2]), rng.uniform(box[1], box[3])
        x, y = round(x, 7), round(y, 7)
        if any(inside(x, y, r) for r in city["rings"]):
            seen.add((x, y))
    return sorted(seen)


def terminal(rng: random.Random) -> tuple[str, int, str, str]:
    """(terminal type, ports, splitter, port capability) for one point."""
    r = rng.random()
    kind = "TO" if r < 0.01 else "UNKNOWN" if r < 0.02 else "CTO"
    ports = 16 if rng.random() < 0.66 else 8
    return kind, ports, f"1x{ports}", "DUAL" if rng.random() < 0.2 else "GPON"


def rows(data: Path, seed: int = SEED):
    rng = random.Random(seed)
    for city in municipalities(data):
        for lng, lat in points(city, max(1, city["population"] // RESIDENTS_PER_CTO), rng):
            kind, ports, splitter, capability = terminal(rng)
            row = [NETWORK, ORIGIN, city["code"], "SP", city["name"].upper(), f"{lat:.7f}", f"{lng:.7f}", splitter,
                   kind, capability]
            for _ in range(ports):
                yield row


def write(out: Path, data: Path, seed: int = SEED) -> dict:
    out.parent.mkdir(parents=True, exist_ok=True)
    n_rows, points_by_city = 0, {}
    with out.open("w", encoding="utf-8", newline="\n") as f:
        f.write(";".join(HEADER) + "\n")
        for row in rows(data, seed):
            f.write(";".join(row) + "\n")
            n_rows += 1
            points_by_city.setdefault(row[4], set()).add((row[5], row[6]))
    return {"file": str(out), "rows (ports)": n_rows, "points": sum(map(len, points_by_city.values())),
            "by_city": {c: len(p) for c, p in points_by_city.items()}}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sim.ftth_inventory", description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True, help="folder with the IBGE municipality files")
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # city names (São Paulo) on a cp1252 console
    print(json.dumps(write(args.out, args.data, args.seed), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
