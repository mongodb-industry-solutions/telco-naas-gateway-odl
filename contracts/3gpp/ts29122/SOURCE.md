# 3GPP TS 29.122 (T8) MonitoringEvent: referenced, not copied

The exposure function's monitoring notifications (`nef.monitoring`) follow 3GPP TS 29.122, the T8 northbound API. The OpenAPI files are © 3GPP Organizational Partners, all rights reserved, so this public repository **does not copy them**. It records where they are and their hashes, and `schemas/nef-monitoring-notification.schema.json` declares the documented subset we emit, field by field from these files.

| File (3GPP Forge `all/5G_APIs`, branch `REL-18`) | Version | sha256 (read 2026-10-28) |
|---|---|---|
| `TS29122_MonitoringEvent.yaml` | `3gpp-monitoring-event` 1.3.0, TS 29.122 V18.6.0 | `498fcdf501cd6ff24c68423847f1323975e9359ca07d05aeae536d8ebcdad543` |
| `TS29122_CommonData.yaml` | TS 29.122 V18.6.0 | `63844493dc494c677d1bf9d53939f3279096fb8b63e4e86e7b8d09b7138923d2` |
| `TS29571_CommonData.yaml` | TS 29.571 (Rel-18) | `aaff81ee4d8b5d75b6b7c0c995fe3e4b3bd11145a217ddf09595f550e99ef514` |

URL pattern: `https://forge.3gpp.org/rep/all/5G_APIs/-/raw/REL-18/<file>`. `REL-19` carries 1.4.1 (V19.7.0); Rel-18 is used because the fields we use are identical in both.

## The subset we use
- **`MonitoringNotification`:** `subscription` (`Link`, required), `monitoringEventReports[]`, `cancelInd`.
- **`MonitoringEventReport`:** `monitoringType` (required), `eventTime` (`DateTime`), `externalId` (`<local>@<domain>`), `msisdn` (TS 23.003 clause 3.3: digits, no `+`), `imeiChange` (`AssociationType`: `IMEI` | `IMEISV`), `roamingStatus` (boolean), `plmnId {mcc: ^\d{3}$, mnc: ^\d{2,3}$}`.
- **`MonitoringType`** is an extensible enum (3GPP's anyOf of 20 known values plus a free string for forward compatibility). The schema accepts any string, as 3GPP does. The `nef-monitoring` processor projects `CHANGE_OF_IMSI_IMEI_ASSOCIATION` and `ROAMING_STATUS`, and sends other types to the DLQ with `_check = "projection"`.
- **Finding:** the device-change report carries `imeiChange` and `eventTime` only, so no IMEI or TAC. `device_changes[]` holds `{ts, association_type, event_id, via}`, and that is all CAMARA Device Swap needs.
