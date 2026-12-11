"""The fiber-availability script's locations: where a store checks fiber.

Coordinates only: geocoding is not the gateway's, so each address is the scenario's label for fixed
coordinates. The gateway's receipts keep a hash of the request, never these coordinates. They are synthetic
fiber-availability locations, answered from the synthetic FTTH inventory (`sim/ftth_inventory.py`), where Jundiaí is
the 12th of the 12 cities and Rio Branco (Acre) has no inventory at all.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Location:
    key: str
    label: str
    lat: float
    lng: float
    expect: str  # what the script expects the gateway to answer


JUNDIAI = Location("jundiai", "Avenida Nove de Julho 3730, Jundiaí (SP)", -23.1946, -46.8963, "proximity_available")
RIO_BRANCO = Location("rio-branco", "Rua Barbosa Lima, Rio Branco (AC)", -9.9747, -67.8106, "no_nearby_network")
CAMPINAS_FULL = Location("campinas-full", "Rua Barão de Jaguara, Campinas (SP)", -22.9068, -47.0626, "proximity_full")

SCRIPT = (JUNDIAI, RIO_BRANCO, CAMPINAS_FULL)
BY_KEY = {loc.key: loc for loc in SCRIPT}
