# CAMARA CallForwardingSignal r3.3: imported API definition and test definitions (do not edit)

- **Repository:** `camaraproject/CallForwardingSignal`, tag `r3.3` (commit `e7629fa72b58f6c912fd5b7e3f4dd6b083a1a955`), released 2025-09-16. The latest non-pre-release on 2026-10-30, pinned.
- **Imported 2026-10-30** with `gh api -H "Accept: application/vnd.github.raw" …/contents/<path>?ref=r3.3`, byte for byte.

| File | Upstream path | `info.version` | sha256 |
|---|---|---|---|
| `call-forwarding-signal.yaml` | `code/API_definitions/` | 0.4.0 | `553015e6d917ad0c137e284747ca33d8d2558ef4af1bdc344f1c4c4b76ffbaf4` |
| `call-forwarding-signal-retrieveCallForwarding.feature` | `code/Test_definitions/` | — | `f0f3f004b00813709fc0b78167014c6bad2a44783bf4024aa7922d0e046a6e7e` |
| `call-forwarding-signal-retrieveUnconditionalCallForwarding.feature` | `code/Test_definitions/` | — | `3a82d8dc5cd411c9afcda5c9fa74480bd0385b7c6cf1606d8298dbc0af7d4824` |

The project's tests check these hashes against the files.

## What the gateway reads from it
- **Operations,** under `{apiRoot}/call-forwarding-signal/v0.4`, both taking `CreateCallForwardingSignal {phoneNumber?}`:
  - `POST /unconditional-call-forwardings` (`retrieveUnconditionalCallForwarding`) → `UnconditionalCallForwardingSignal {active}`;
  - `POST /call-forwardings` (`retrieveCallForwarding`) → `CallForwardingSignal`, an **array** of `inactive`, `unconditional`, `conditional_busy`, `conditional_not_reachable` or `conditional_no_answer`, with `minItems: 1`.
- **The data:** provisioning's completed orders on the call-forwarding service (`forwarding_change` on the provisioning topic), merged as the current state `call_forwarding {unconditional, types[], as_of, event_id, via}`.
- **The adapter** (`services/answer/adapters/call_forwarding.py`):
  - `active` is whether unconditional forwarding is on;
  - the array is the active types, or `["inactive"]` when none.
  - A line with no completed order answers inactive, because provisioning is the system of record. The receipt records `result.no_fact: ["call_forwarding"]` and no as-of.
- **Extensions:** a premium tier's extension fields ride on `/unconditional-call-forwardings`' object. `/call-forwardings` answers the bare array, which has nowhere to carry one; the receipt's coverage says so.
- **Errors used:** `400 INVALID_ARGUMENT`, `404 IDENTIFIER_NOT_FOUND`, `422 MISSING_IDENTIFIER` and `429 QUOTA_EXCEEDED`, all declared on both operations, and Commonalities' `503 UNAVAILABLE`. `501` is declared on `/call-forwardings` for operators that don't implement it; this one does.

## Upstream notes
- **`retrieveCallForwarding` scenarios 02 and 03** expect "a string with the value inactive". The same feature's scenario 01 requires the body to comply with `CallForwardingSignal`, an array with `minItems: 1`. The schema governs: inactive is `["inactive"]`.
- **Scenarios 400.2 ("{}" → 400) and 422.1 (phoneNumber not included → 422 MISSING_IDENTIFIER)** both describe a body without `phoneNumber`, in 2-legged access. The gateway reads `{}`, and no body, as 400.2. A non-empty body without the number is 422.1.
- **Tag names repeat** across the two feature files, e.g. `call_forwarding_signal_400.1_no_request_body`. The project's contract test keys each tag by its file.
