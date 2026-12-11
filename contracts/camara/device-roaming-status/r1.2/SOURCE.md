# CAMARA DeviceRoamingStatus r1.2: imported API definition and test definitions (do not edit)

- **Repository:** `camaraproject/DeviceRoamingStatus`, tag `r1.2` (commit `732c854a78c2955c21e326669496f4e70cb1156a`), released 2025-09-16. The latest non-pre-release on 2026-10-30, pinned.
- **Imported 2026-10-30** with `gh api -H "Accept: application/vnd.github.raw" …/contents/<path>?ref=r1.2`, byte for byte. The subscriptions definition (`device-roaming-status-subscriptions.yaml`) and its features are not imported: the gateway sells the pull product only.

| File | Upstream path | `info.version` | sha256 |
|---|---|---|---|
| `device-roaming-status.yaml` | `code/API_definitions/` | 1.1.0 | `ce5cca244cdbee238a5107da30e4f35d81cc02e6d67e44eb30a6f1c341ba1bd4` |
| `device-roaming-status.feature` | `code/Test_definitions/` | — | `c7fcc4a826e25e555b25d4624329803ccfd1a57491ba60dfd3e10fbfd947f204` |

The project's tests check these hashes against the files.

## What the gateway reads from it
- **Operation:** `POST /retrieve` (`getRoamingStatus`) under `{apiRoot}/device-roaming-status/v1`. Request `RoamingStatusRequest {device?}`, where `Device` is `{phoneNumber, networkAccessIdentifier, ipv4Address, ipv6Address}` with `minProperties: 1`. Response `RoamingStatusResponse {device?, lastStatusTime, roaming, countryCode?, countryName?}`.
- **`countryCode`** is the visited network's Mobile Country Code as an integer; **`countryName`** is an array of ISO 3166 alpha-2 codes (an MCC can cover several territories). Both only when roaming (feature scenario 02: absent when not).
- **The adapter** (`services/answer/adapters/roaming_status.py`):
  - `roaming` from `roaming.roaming`;
  - `lastStatusTime` from the report's source time (`as_of.roaming`);
  - the country through the declared derivation `country_from_mcc` over `roaming.plmn`, which is derive-only and never leaves raw.
  - The optional `device` echo is not sent, so the request's identifiers stay at the edge.
- **Identifiers:** `phoneNumber` is the one this operator supports. A device object naming only other identifiers is `422 UNSUPPORTED_IDENTIFIER`; no device is `422 MISSING_IDENTIFIER` (2-legged access only).
- **Errors used:** `400 INVALID_ARGUMENT`, `404 IDENTIFIER_NOT_FOUND`, `422 SERVICE_NOT_APPLICABLE` (a line with no roaming report: never told its state, so no guess), the 422 identifier codes above, `429 QUOTA_EXCEEDED` and `503 UNAVAILABLE`, all declared for `/retrieve`.

## Upstream notes
- Scenario `C01.02`'s example table names `$.device.networkIdentifier`; the schema's property is `networkAccessIdentifier`. The contract test uses the schema's name.
- `LastStatusTime`'s description says "reachability status": a copy slip from Device Reachability Status. The operation is about roaming; we read it as the roaming status's time.
