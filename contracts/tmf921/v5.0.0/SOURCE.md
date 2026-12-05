# TM Forum TMF921 Intent Management API v5.0.0: imported API definition (do not edit)

- **Repository:** `tmforum-apis/TMF921_Intent`, tag `v5.0.0` (commit `9fdb34a79cd814222808542f1175d93e6399e0b8`), released 2025-10-03. The latest non-pre-release on 1 Nov 2026, pinned.
- **Imported 2026-11-01** with `gh api -H "Accept: application/vnd.github.raw" …/contents/<path>?ref=v5.0.0`, byte for byte.
- **Licence:** Apache License 2.0 (`LICENSE`, imported beside the definition). Copyright © TM Forum.

| File | Upstream path | `info.version` | sha256 |
|---|---|---|---|
| `TMF921_Intent_Management_v5.0.0.oas.yaml` | `/` | 5.0.0 | `29745fdc5c9490f69ccc664763071c21fb5d4bb62d3ed7381701480279ff2b57` |
| `LICENSE` | `/` | — | `c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4` |

The project's tests check these hashes against the files.

## What the gateway makes of it: a fit check, not a served API
Imported to decide whether site connectivity's order could be a TMF921 `Intent`. It could not, and the gateway's contract is authored (`contracts/gateway/site-connectivity/v0/`), labelled honestly as not TMF921:

- **An intent's content is an expression.** `Intent.expression` is an `IntentExpression`: Turtle or JSON-LD in the TM Forum Intent Ontology, free-form RDF. The targets (POS latency, availability, segmentation) would be statements in it. The gateway's rule is that a product's `fields[]` is the only thing that can leave and that the contract is typed: an ontology expression can't be allow-listed field by field, and neither the buyer's agent nor IBN speaks the ontology.
- **The typed alternative is untyped.** `characteristic[]` (name, value) could carry the targets, at the price of no schema for them.
- **`lifecycleStatus` is a free string,** and IBN's lifecycle (`submitted → feasible → planned → active`, `cancelled`) has no counterpart in the spec; its feasibility report and compliance would be `IntentReport` expressions, again ontology.
- **What is borrowed:** the resource idea (an order is a created resource with a lifecycle, read back by id) and the vocabulary (`validFor`, intent, report). The path set (`/intent`, `/intentSpecification`, `/hub`, listeners) is not served.

If a buyer speaks TMF921, a TMF921 façade over the same orders is an adapter on this contract, not a rewrite.
