# CAMARA DeviceSwap r4.3: imported API definition and test definitions (do not edit)

- **Repository:** `camaraproject/DeviceSwap`, tag `r4.3` (commit `5194cabf747a42f354ca42fe89b20cc7163377de`), released 2026-10-19. The latest non-pre-release on 2026-10-28; `r4.2` and `r4.1` are pre-releases, `r3.2` (2025-09-18) the previous public release.
- **Imported 2026-10-28** with `gh api -H "Accept: application/vnd.github.raw" …/contents/<path>?ref=r4.3`, byte for byte (LF line endings upstream; `.gitattributes` keeps `contracts/**` un-normalised):

| File | Upstream path | `info.version` | sha256 |
|---|---|---|---|
| `device-swap.yaml` | `code/API_definitions/` | 1.1.0 | `3b6d3516e0916a8346381bcbf8cd0c50acfc87befa61cc7310f9bef61e853729` |
| `device-swap-checkDeviceSwap.feature` | `code/Test_definitions/` | — | `fa2cc8dd75ab9891e225cfdc34c53d7ff54ff10341302ceddccc3adeb023cbd3` |
| `device-swap-retrieveDeviceSwapDate.feature` | `code/Test_definitions/` | — | `4ba0c9d0b2193be61b343f098a63fdb0a4c07e5fb9d66ff75f6573a7c36528c4` |

The project's tests check these hashes against the files.

## What the gateway reads from it
- **Operations:** `POST /retrieve-date` (`retrieveDeviceSwapDate` → `DeviceSwapInfo {latestDeviceChange, monitoredPeriod?}`) and `POST /check` (`checkDeviceSwap`, request `CreateCheckDeviceSwap {phoneNumber?, maxAge}` → `CheckDeviceSwapInfo {swapped}`).
- **`maxAge`:** hours, `minimum: 1`, **`maximum: 2400`**, `default: 240`. The maximum sets the `device_changes` window: **2,400 h, the same as SIM Swap.** The spec says 2,400, not 720 h ("change of device in the last 30 days"), and the spec governs.
- **Definition of a device swap:** "the association between a user's mobile phone number (MSISDN) and a device (IMEI) is created for the first time or changes for any reasons". That is exactly what the T8 `CHANGE_OF_IMSI_IMEI_ASSOCIATION` report announces, with no device identity (see `contracts/3gpp/ts29122/SOURCE.md`).
- **`retrieve-date` with no change in the window:** `latestDeviceChange: null`, optionally with `monitoredPeriod` (days) to say the operator watched that long and saw none. With a 2,400 h window the honest `monitoredPeriod` is 100.
- **Errors used by the answer service:** `IDENTIFIER_NOT_FOUND` (404, narrowed in r4.x), `OUT_OF_RANGE` (400, `maxAge` beyond 2,400), and the 422 identifier pair `MISSING_IDENTIFIER` / `UNNECESSARY_IDENTIFIER`.

## Upstream notes
- The `info.description` introduction reads "providing real-time information about whether the **SIM card** associated with a user's phone number has been transferred": a copy slip from SimSwap (the same class as the `Swapped` description slip noted in `../sim-swap/r3.3/SOURCE.md`). The definitions and operations are about the device; we use those.
- `retrieve-date` may return the first use of the number in a device when no swap was ever made and the operator monitors without limit. We monitor a 2,400 h window, so we return `null` + `monitoredPeriod` instead.
