# CAMARA SimSwap r3.3: imported API definitions and test definitions (do not edit)

- **Repository:** `camaraproject/SimSwap`, tag `r3.3` (tag object `6008716efcbe055a6ef71ef74df59b2d53e70b30`), released 2025-12-01. Latest non-pre-release on 2026-10-09; `r4.1` (2026-10-06) is a pre-release.
- **Imported 2026-10-09** with `gh api … /contents/code/API_definitions/<file>?ref=r3.3`, byte for byte:

| File | `info.version` | sha256 |
|---|---|---|
| `sim-swap.yaml` | 2.1.0 | `b0cda1408fc88b366fc16d04f157478205a1736e81393332172a67f20832648c` |
| `sim-swap-subscriptions.yaml` | 0.3.0 | `e3d2d6132cf87e7739a567a1e7ca6e3dc5baa729d501b9b211a72946223aff86` |

- **Test definitions imported 2026-10-29** from `code/Test_definitions/` at the same tag, with `gh api -H "Accept: application/vnd.github.raw" …/contents/<path>?ref=r3.3`, byte for byte:

| File | Scenarios | sha256 |
|---|---|---|
| `sim-swap-checkSimSwap.feature` | 18 | `9d273fba5cf8cf883838ce65cb80c54b061ed04e2a62c87d3ac801e168e881f8` |
| `sim-swap-retrieveSimSwapDate.feature` | 13 | `21096a1c90bcd7b552127f05c11923d2f22812933c83d4362da3e4cddd4cd1a7` |
| `sim-swap-subscriptions.feature` | 24 | `b861fe1e004910ec2f7f80c5f8cac75b1cd63b103f6d44c4d6bcd9b919fe49ab` |

  The answer service's contract tests (in the project's tests) translate every scenario of the first two, or list it as not applicable with the reason. The subscriptions definitions have their own contract test, which translates 19 of the 24 scenarios (5 with a recorded deviation where the feature contradicts the YAML or the identity rule) and lists 5 as not applicable.
- **Hashes are checked** against the files by the project's tests.
- **Used by:** the lag observer's ungoverned preview (`EventSimSwap`, type `org.camaraproject.sim-swap-subscriptions.v0.swapped`), validated in the project's tests.
- **Upstream note:** the `Swapped` schema's description reads "Event detail structure for ROAMING_ON & ROAMING_OFF event", a copy-paste slip in the spec. Its properties (`phoneNumber`, required `subscriptionId`) are what we use.
