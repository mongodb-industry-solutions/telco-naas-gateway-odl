# TM Forum TMF931 Open Gateway Onboarding and Ordering v5.2.1: imported API definition (do not edit)

- **Repository:** `tmforum-apis/TMF931_OpenGatewayOnboardingAndOrderingComponentSuite`, tag `v5.2.1` (commit `7c1652f12d7bb3b159557490193d8c22ddde938e`), released 2026-03-12. The latest non-pre-release on 2026-10-30, pinned.
- **Imported 2026-10-30** with `gh api -H "Accept: application/vnd.github.raw" …/contents/<path>?ref=v5.2.1`, byte for byte.
- **Licence:** Apache License 2.0 (`LICENSE`, imported beside the definition, as the licence asks of a redistribution). The repository is TM Forum's mirror of the official version; the authoritative source is the TM Forum Open API directory. Copyright © TM Forum 2025.

| File | Upstream path | `info.version` | sha256 |
|---|---|---|---|
| `TMF931-Open_Gateway_Operate_API_Onboarding_and_Ordering-v5.2.1.oas.yaml` | `/` | 5.2.1 | `f058f129fa9e78f1050a1ee14996c4b2c09abb9aae60bc6431f7cadc1d699cc9` |
| `LICENSE` | `/` | — | `a6cba85bc92e0cff7a450b1d873c0eaa2e9fc96bf472df0247a26bec77bf3ff9` |

The project's tests check these hashes against the files.

## What the gateway reads from it
TMF931 is the GSMA Open Gateway's **channel partner ↔ operator** ordering API: a composite of TMF622 (ordering), TMF637 (inventory), TMF669 (party roles) and TMF639. The desk serves the ordering part (`services/desk/tmf931.py`):

- **`POST /apiProductOrder`** (`createApiProductOrder`): the request is validated against `ApiProductOrder_FVO`, and each order item against the schema its `@type` names (the discriminator). The answer is `201` with an `ApiProductOrder_RES` in state `acknowledged`, each item `completed` or `rejected` with its `stateReason`, as the spec's own example answers.
  - **An `ApiProductOrderItemAdd`** names a `productOffering` (the product's id in the catalog) and a `productAction.targetApplication` (one of the partner's applications). Completed, it makes a production grant: `origin: tmf931:<orderId>`, the partner carried, quota and rating per the product's Offer.
  - **Then `ApiProductOrderStateChangeEvent`** is posted to the partner's listener, `{order_callback}/listener/apiProductOrderStateChangeEvent`, with the order `completed`, `rejected` or `partial`.
- **`GET /apiProductOrder/{id}`** (and the list): the partner's own orders.
- **`GET /apiProduct/{id}`** (and the list): the **inventory**, i.e. what the partner holds through its orders (one `ApiProduct` per grant an order made), each linked to its order item. Not a catalog: what may be ordered is a `ProductOffering`, which is TMF620's and not in this suite.

## Not served in the demo
- **Applications and application owners** (`/application`, `/applicationOwner`, their events): Lattice's applications are onboarded in the seeded registry.
- **`/hub`** (listener registration): Lattice's listener is seeded as its `order_callback` on the buyers registry, as a registered hub would record it.
- **Modify and delete order items:** an `ApiProductOrderItemModify` or `ProductOrderItemDelete` item is accepted as valid and rejected with its reason.
- **`/monitor`**, `Fields`, `offset`/`limit` paging and filters.

## Upstream notes
- **`servers[0].url`** is `{apiRoot}/openGatewayOperateAPIOnboardingAndOrdering/v5/`, while `apiRoot`'s default and only enum value already ends in `/tmf-api/openGatewayOperateAPIOnboardingAndOrdering/v5`. The spec's examples' `href`s (`https://mycsp.com/tmf-api/openGatewayOperateAPIOnboardingAndOrdering/v5/apiProductOrder/…`) read `apiRoot` as `…/tmf-api`, and so does the desk: `/tmf-api/openGatewayOperateAPIOnboardingAndOrdering/v5`.
- **No `securitySchemes`.** The partner is authenticated at the operator's ingress in a deployment; in the demo it names itself in `X-Channel-Partner`, a simulation marker like the answer service's `X-Caller`.
- **The example's `ProductStatusType` has `"aborted "`** with a trailing space; the desk never uses it.
