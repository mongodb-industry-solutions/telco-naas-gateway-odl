# TM Forum TMF635 Product Usage Management v5.0.0: imported API definition (do not edit)

- **Repository:** `tmforum-apis/TMF635_UsageManagement`, tag `v5.0.0` (commit `3be6eb8098ff4026044a984d49ed624d1ce82825`), released 2026-03-23. The latest non-pre-release on 2026-11-01, pinned.
- **Imported 2026-11-01** with `gh api -H "Accept: application/vnd.github.raw" …/contents/<path>?ref=v5.0.0`, byte for byte. The repository also holds v4 Swagger files; only the v5 definition is imported.
- **Licence:** Apache License 2.0 (`LICENSE`, imported beside the definition, as the licence asks of a redistribution). The repository is TM Forum's mirror of the official version; the authoritative source is the TM Forum Open API directory.

| File | Upstream path | `info.version` | sha256 |
|---|---|---|---|
| `TMF635-Product_Usage_Management-v5.0.0.oas.yaml` | `/` | 5.0.0 | `8fb4f765dc66ba5383a6ce9ea240e54e521a68c3485b53199929c2db98ae58be` |
| `LICENSE` | `/` | — | `8831a87e6fda074716c4d51d9ede7157396414252e4f7ea759ef33200b2e61cf` |

The project's tests check these hashes against the files.

## What the gateway reads from it
TMF635 is how a party reads the usage an operator recorded and rated. The desk serves it to the channel partner, read-only (`services/desk/tmf635.py`), under `/tmf-api/productUsageManagement/v5` (the spec's `servers[0]`):

- **`GET /productUsage`** (`listProductUsage`) and **`GET /productUsage/{id}`** (`retrieveProductUsage`): the rated usage of the applications the partner brings, as `ProductUsage_RES`. One record per usage rollup on the customer line with rated calls: the Settlement page's partner rows, so the export, the page and the receipts agree (reconciled live).
- **A record:** `status: rated`, `usageType: apiCall`; the day, application, environment, calls, rated and refused calls, the rollup's cut-off and whether the day is complete as `usageCharacteristic`s; the rated amount, and the partner's configured share of it, as `usageProductPrice` (`Price.dutyFreeAmount`); the customer organisation and the channel partner as `relatedParty`; the product as `usageSpecification`; the grant as `product`, linked to TMF931's inventory (`apiProduct`) when an order made it.
- **Filters:** `usageDate`, `usageDate.gte`, `usageDate.lte` (TMF630 attribute filtering on the day), `offset` and `limit`; `X-Total-Count` and `X-Result-Count`.

## Not served in the demo
- **`POST`, `PATCH` and `DELETE /productUsage`:** the operator records usage, from its receipts; a partner reads it.
- **`/exportJob`, `/hub` and the listeners:** a bulk export and its notifications.
- **`fields`, `sort`, `filter` (JSONPath), `before`/`after` cursors.**

## Upstream notes
- **`servers[0].url`** is `{apiRoot}/tmf-api/productUsageManagement/v5/`, with `apiRoot` `http://serverRoot`: the desk serves the path from `/tmf-api`, as for TMF931.
- **No `securitySchemes`.** The partner names itself in `X-Channel-Partner`, a simulation marker, as for TMF931.
