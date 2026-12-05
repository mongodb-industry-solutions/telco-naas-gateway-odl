# CAMARA Quality-On-Demand and QoS Profiles, r3.2: imported API definitions and test definitions (do not edit)

- **Repository:** `camaraproject/QualityOnDemand`, tag `r3.2` (commit `9cb179fd3b63f43d564c76689295cd681e723548`), released 2025-09-16. The latest non-pre-release on 1 Nov 2026 (`r4.2` and `r4.1` are pre-releases; `r3.1` too), pinned. It carries both definitions the gateway serves: `quality-on-demand` 1.1.0 and `qos-profiles` 1.1.0. The separate `camaraproject/QoSProfiles` repository has only `r1.1`, a pre-release, so QoS Profiles is taken from here, at the same pin.
- **Imported 2026-11-01** with `gh api -H "Accept: application/vnd.github.raw" …/contents/<path>?ref=r3.2`, byte for byte (LF line endings upstream; `.gitattributes` keeps `contracts/**` un-normalised). Not imported: `qos-provisioning` (the gateway doesn't serve it).

| File | Upstream path | `info.version` | sha256 |
|---|---|---|---|
| `quality-on-demand.yaml` | `code/API_definitions/` | 1.1.0 | `b50893bacfeeb45631f36dbfdc8f6e09de4a6e3b4d9a4515404b9c5765b02c31` |
| `qos-profiles.yaml` | `code/API_definitions/` | 1.1.0 | `12d7130e6342da634759e3691a8c4a6bbf3f41aa0b717ef80f4b1e9e1336d31c` |
| `quality-on-demand-createSession.feature` | `code/Test_definitions/` | — | `3fd3182f2ed9937d12f979e7f329df6d91ed2d23aa45a9898bbba34b66a56b04` |
| `quality-on-demand-deleteSession.feature` | `code/Test_definitions/` | — | `f57bdb973292cf56b31ca955e6d8324d9325aeda513f32e07c0647dbc51922fb` |
| `quality-on-demand-extendQosSessionDuration.feature` | `code/Test_definitions/` | — | `1d030c489dc5453ab103c5b5334985896d98dbd17bc0741763b8f7c86cf55e56` |
| `quality-on-demand-getSession.feature` | `code/Test_definitions/` | — | `841d67fea5220daef248daa67ec7f56f315417a099b61a6449beb763a09257d1` |
| `quality-on-demand-retrieveSessionsByDevice.feature` | `code/Test_definitions/` | — | `a1eb3a9b2492c3b302b62843c36a061658f8711bc05e9e9514664d6d9c1f9960` |
| `qos-profiles-getQosProfile.feature` | `code/Test_definitions/` | — | `814556fe52f2960f4c640ac541c36f240f213baec7c703a68dc001a12ca913a6` |
| `qos-profiles-retrieveQoSProfiles.feature` | `code/Test_definitions/` | — | `abc7aa92db0874f5c9e7c2140319c80c87f07a4b209cbe6c8c278a9103421306` |

The project's tests check these hashes against the files.

## What the gateway reads from it, and what it serves
- **Served** (`services/answer/sessions.py`): `createSession`, `getSession`, `deleteSession`, `retrieveSessionsByDevice` and, of QoS Profiles, `retrieveQoSProfiles` and `getQosProfile`. The base paths are the definitions' own: `{apiRoot}/quality-on-demand/v1` and `{apiRoot}/qos-profiles/v1`, behind `/p/{product_id}`.
- **Not served, and said so:** `extendQosSessionDuration` (a session runs the duration the layer granted); `sink` and `sinkCredential` (no `QOS_STATUS_CHANGED` notifications: a request that names one is `400 INVALID_ARGUMENT`, never ignored); `devicePorts` and `applicationServerPorts` (refused the same way); every device identifier but `phoneNumber` (`422 UNSUPPORTED_IDENTIFIER`, as the definition allows an operator to support a subset); the 3-legged flow (every caller here is 2-legged, so `device` is required: `422 MISSING_IDENTIFIER`).
- **The device:** the phone number is hashed at the edge and never stored; a device must be one the buyer registered at one of its own sites, whose site order is active. Otherwise `404 IDENTIFIER_NOT_FOUND`, the same whether the number exists or not. A response never echoes `device`: the definition makes it optional.
- **`duration`:** the layer grants the same or another within the profile's limits (`minDuration`, `maxDuration`); the response reports what was granted, and the session ends when the layer says it has (`DURATION_EXPIRED`), when the buyer deletes it (`DELETE_REQUESTED`) or when its site order is cancelled (`NETWORK_TERMINATED`).
- **A session the layer rejects** is `201` with `qosStatus: UNAVAILABLE` and `statusInfo: NETWORK_TERMINATED`, as the definition describes for a network that fails to provide the session; the layer's reasons stay on the receipt.
- **Errors beyond the definition:** `409 CAPACITY_EXHAUSTED` (the area's session budget for the profile is spent; declared in the product's `extension_errors`). `422 QUALITY_ON_DEMAND.QOS_PROFILE_NOT_APPLICABLE` is the definition's own, used for a profile the layer doesn't publish or doesn't offer.

## Upstream notes
- `r4.x` drops `qos-profiles.yaml` from this repository (it moves to `QoSProfiles`); `r3.2` is the last tag with both together.
- `QosProfileName` allows `format: string`, which isn't a JSON Schema format: validators ignore it.
