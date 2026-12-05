"""Device Roaming Status: is the subscriber roaming, and in which country.

Reads `roaming` (current state, from the exposure function's ROAMING_STATUS reports; ingest/nef_monitoring). `roaming`
leaves as it is; the visited PLMN is derive-only (facts, not judgments: the registry's `roaming.plmn`), so the
country leaves only through the declared derivation `country_from_mcc`, and only when the product declares it
(products.derivations). `lastStatusTime` is the report's source time, never the time of the answer.

A line with no roaming report is SERVICE_NOT_APPLICABLE (422, declared by the spec): the gateway has never been told
its status, and saying "not roaming" would be a guess. The Sandbox's roaming lever gives a line a report.
"""

from __future__ import annotations

from services.answer.adapters.values import wire

DERIVATION = "country_from_mcc"

# Mobile Country Code → ISO 3166-1 alpha-2 (ITU-T E.212's assignments, the countries the demo's PLMNs use and their
# neighbours). A code shared by several territories names them all (340: the French Antilles); 901 is international
# (no country). A code not listed leaves its countryCode and no countryName, which the spec allows.
MCC_COUNTRIES: dict[str, tuple[str, ...]] = {
    "202": ("GR",), "204": ("NL",), "206": ("BE",), "208": ("FR",), "214": ("ES",), "222": ("IT",), "228": ("CH",),
    "232": ("AT",), "234": ("GB",), "235": ("GB",), "238": ("DK",), "240": ("SE",), "242": ("NO",), "244": ("FI",),
    "260": ("PL",), "262": ("DE",), "268": ("PT",), "272": ("IE",), "302": ("CA",),
    **{str(m): ("US",) for m in range(310, 317)},
    "334": ("MX",), "340": ("BL", "GF", "GP", "MF", "MQ"), "404": ("IN",), "405": ("IN",), "440": ("JP",),
    "441": ("JP",), "450": ("KR",), "460": ("CN",), "505": ("AU",), "724": ("BR",), "901": (),
}


def country_from_mcc(mcc: str) -> tuple[int, list[str]]:
    """(countryCode, countryName): the MCC as the integer the spec asks for, and its ISO alpha-2 countries."""
    return int(mcc), list(MCC_COUNTRIES.get(mcc, ()))


def derives_country(product: dict) -> bool:
    return any(d.get("derivation_id") == DERIVATION and d.get("field_id") in product.get("fields", [])
               for d in product.get("derivations", []))


def project(product: dict, record: dict) -> tuple[dict, dict]:
    """RoamingStatusResponse from the current state. The country only when roaming and only through the derivation
    the product declares; `device` is not echoed (the request's identifiers stay at the edge, off the receipt)."""
    state = record["roaming"]
    body = {"lastStatusTime": wire(state.get("as_of") or (record.get("as_of") or {}).get("roaming")),
            "roaming": bool(state.get("roaming"))}
    plmn = state.get("plmn") or {}
    if body["roaming"] and plmn.get("mcc") and derives_country(product):
        code, names = country_from_mcc(plmn["mcc"])
        body["countryCode"] = code
        if names:
            body["countryName"] = names
    return body, state
