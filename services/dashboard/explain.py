"""Hover explanations: how each mechanism works, and why it rests on MongoDB.

One place, so the claims can be reviewed together. Each states what the code does, in the project's
vocabulary (product-scoped fact record, receipt, legal basis, richer delivery), and claims nothing that
isn't built or measured. Shown on hover and on keyboard focus; never the only place a value appears.
"""

EXPLAIN = {
    "two_clocks": (
        "Two clocks, both real. Receipt clock: merge_time is stamped by the cluster ($$NOW) inside the same write "
        "that merges the fact, so no second write and no client clock is involved. Panel clock: the change stream's "
        "wallTime, the commit time of that write, read by a consumer that resumes exactly from its saved token. "
        "Both are MongoDB server time; event_time is the source's own clock."
    ),
    "one_write": (
        "One pipeline per source, one atomic write per event. Atlas Stream Processing merges each event into the "
        "subscriber's document with a whenMatched pipeline: drop a repeated event_id, append, trim the 100-day window "
        "measured from source time, sort, and stamp as_of and merge_time. The windowed history lives inside the "
        "record, so 'when was the last swap, and through which channel' is one indexed read, with no join and no "
        "second store."
    ),
    "percentiles": (
        "Nearest-rank p50/p95 per time bucket, computed in the aggregation pipeline itself (queries/lag_buckets.json), "
        "the same definition the propagation harness uses. Cold-path, late and induced-downtime arrivals (the harness's "
        "deliberate processor stop) are excluded from the percentiles and drawn as their own points instead, so they "
        "are never averaged away."
    ),
    "cold_path": (
        "The first observation after five minutes or more with none. It is a stated proxy for ingest waking up from "
        "idle. The latency harness measured about 0.6 s cold against a p50 of 37 ms steady, with its Kafka producer "
        "pre-warmed, so the cold cost is ingest's, not the client's."
    ),
    "clock_ahead": (
        "A negative lag means the source's clock was ahead of the cluster's. It is recorded signed and never clamped: "
        "it is evidence of clock skew, not an error to hide. Sources are NTP-synced and the harness refuses more than "
        "±250 ms of skew."
    ),
    "late": (
        "A late arrival landed behind a newer fact. It is placed by its source time (event_time), not by arrival, "
        "and it leaves as_of and merge_time unchanged, because the newest fact did not change."
    ),
    "dlq": (
        "Rejections are controls, not losses. Every rejected event lands in an ordinary MongoDB collection, keeping "
        "the document as it was at the failing stage; _check names the control. It is queried with the same driver "
        "and query language as the facts, so there is no separate log system to reconcile."
    ),
    "check_envelope": (
        "envelope: the event failed the envelope contract: its shape, its schema_version, or a phone number where "
        "only the number's hash may travel. On the provisioning topic, the seven schema_version 1 events are early "
        "test events, rejected on the processor's first run because the pipeline knows exactly one "
        "payload shape."
    ),
    "check_projection": (
        "projection: the event is well formed and its subscriber is known, but no fact this gateway keeps is made "
        "from that kind of event, for example a reachability report from the exposure function. It is kept here, "
        "not dropped, so adding a product that needs it starts from evidence."
    ),
    "check_known_subscriber": (
        "known_subscriber: no product-scoped fact record exists for the number's hash. Records are created by the "
        "initial sync with a legal basis; an event never creates one. There is no fact record without a legal basis."
    ),
    "edge_vs_store": (
        "Numbers at the edge, hashes in the store. A buyer's CAMARA request carries the phone number; the gateway "
        "hashes it (sha256) to find the record. The store, the bus and every envelope hold only the hash. This "
        "number is synthetic, from Ofcom's drama range, and can never be real."
    ),
    "fact_record": (
        "A product-scoped fact record: one document per subscriber holding exactly the fields the catalog sells, "
        "each fact family stamped with its source time (as_of). It is projected at ingest from a roughly 50-field "
        "source order, so it is not a copy of the source systems and not a subscriber 360. Adding a product adds a "
        "field, with no migration; JSON Schema validates the contract in CI."
    ),
    "projection": (
        "The source sends a TM Forum order-state-change notification. The pipeline keeps five fields (ts, channel, "
        "new_iccid_hash, via, event_id), keyed on stable codes such as channel.id, never on display names. Nothing "
        "outside the allow-list can leave."
    ),
    "legal_basis": (
        "Legal basis per purpose (consent, contract or legitimate interest), versioned, on the record itself. It is "
        "checked at the answer and at emission, in the same read as the facts."
    ),
    "status_pipeline": (
        "Pipelines are versioned in git and deployed by script. Every deployment is appended to a collection with the "
        "pipeline's sha256 and git commit, so 'is the running pipeline the one in the repo?' is a query."
    ),
    "status_images": (
        "Change streams with pre- and post-images give the exact before and after of every write, so a consumer "
        "finds what arrived, even after a restart. Retention is bounded by the oplog window; a consumer resumes "
        "exactly within it."
    ),
    "workspaces_s3": (
        "One entry per application in the buyers registry. Each opens its workspace: products enabled per "
        "environment, the rules its calls are governed by, sandbox scenarios, runtime activity and the "
        "five-dimension trace of every receipt."
    ),
    "workspace_header": (
        "Six facts from the buyers registry, kept apart: organisation, application, authenticated principal, route, "
        "attribution basis and callback. A partner-routed application is reached through the partner's callback, "
        "and the CSP names the organisation only on the stated basis, never by inference."
    ),
    "environments": (
        "Sandbox, preproduction and production are separate grants. Sandbox grants are test-only and never billed, "
        "which rating enforces, not the UI. Production monitor shows real-shaped production traffic as it happens."
    ),
    "entitlement": (
        "A grant is one application's entitlement to one product in one environment, with its purpose, quota and "
        "rating profile. It is a document beside the product it governs, checked at every answer and emission."
    ),
    "policy_context": (
        "The product's requirements (purpose, legal basis, freshness objective) and this application's grant "
        "(quota, rating, validity) are resolved together at request time, in the same read as the facts, and "
        "recorded in the receipt. Nothing outside the product's allow-list can leave."
    ),
    "scenarios": (
        "Named events in the estate, not commands: each publishes through the source system's own door "
        "(Kafka) or calls the product's API, and the gateway reacts as it would in production. The test subscriber "
        "comes from the narrative set (sub-000001 … sub-000010, Ana by default), each with a synthetic number from "
        "Ofcom's drama range."
    ),
    "scenario_1": (
        "Publishes a TM Forum order-state-change event for the test subscriber, channel retail, to the "
        "provisioning topic. Atlas Stream Processing merges it into their fact record in one atomic write, stamped "
        "with source time."
    ),
    "scenario_2": (
        "A Product call: this application calls the selected product's CAMARA operation for the test subscriber, "
        "through the answer service. Standard answers swapped; premium adds the channel, the as-of and how current "
        "it is; an application without a grant is refused with PERMISSION_DENIED. Each call writes one receipt."
    ),
    "product_call": (
        "Calls the product as this application would, in sandbox: the request goes to the answer service at the "
        "product's apiRoot, which checks the grant, the legal basis, readiness and quota at that moment, answers "
        "through the product's allow-list and writes one receipt. The console never writes: it shows the request, "
        "the response and the receipt read back. maxAge is sent as typed, so an invalid value gets the real 400 "
        "and its receipt. Nothing is billed in sandbox."
    ),
    "answer_service": (
        "The service that answers product calls (SIM Swap standard and premium): deterministic, no model on the "
        "path, one receipt per answer. If it is down, products marked live can't be called, and this row says so."
    ),
    "api_root": (
        "Where the product is served. One CAMARA operation can be sold as several catalog products, so each has "
        "its own apiRoot (/p/{product}); under it the path is the CAMARA spec's own, unchanged."
    ),
    "declared_errors": (
        "Every error code this product may return. The CAMARA operation's codes come from the imported spec, per "
        "status; a product may declare more (premium's 503 DATA_FRESHNESS_UNAVAILABLE, for a buyer that chose to "
        "refuse rather than answer stale). No code describes the subscriber: a refusal's reason lives on the "
        "receipt, never on the wire. Commonalities' generic 5xx may occur on any API."
    ),
    "readiness_feeds": (
        "Each feed the answer read, with its watermark at the decision. Facts feeds decide how current the answer "
        "is (the buyer's choice of behaviour); the consent feed decides whether the gateway may answer at all "
        "(the subscriber's protection)."
    ),
    "estate_levers": (
        "Every source event the gateway ingests, for the selected test subscriber, each through its source's own "
        "door: provisioning on Kafka; the exposure function's reports and the consent platform's legal-basis "
        "changes through the receiver, the operator's integration layer. What each changes, and which products "
        "read that, comes from the catalog. The console writes nothing to the gateway's database."
    ),
    "feed_levers": (
        "Pause one source feed to show readiness rather than describe it. The feed's processor stops; events wait "
        "on its topic and land, in order, when it resumes. It resumes by itself after ten minutes. While a demo "
        "environment runs, only the demo's own console can pull these."
    ),
    "feed_provisioning": (
        "The facts' currency. One lever, three behaviours, each the product's or the buyer's choice: standard "
        "answers best effort (STALE_USABLE, as-of disclosed); premium answers and says so (dataStatus STALE, "
        "watermarkAgeMs, still billed); Payments Authorisation chose to refuse (503 DATA_FRESHNESS_UNAVAILABLE)."
    ),
    "feed_consent": (
        "The subscriber's protection. While the gateway can't vouch that the legal basis it holds is still in "
        "force, every product refuses with a generic 503 UNAVAILABLE (PERMIT · OBJECTIVE_BREACHED · NOT_EXECUTED "
        "on the receipt). The gateway never goes silent about a fact it holds; it only pauses to be sure it's "
        "still allowed to speak. The objective is the DPO's setting."
    ),
    "fan_out": (
        "The last event delivered to this application, and what every subscription on that line got. Each delivery is "
        "governed at its own moment (grant, legal basis, quota), delivered or not, with its own receipt: premium "
        "marked, standard the locked CAMARA event. An application with no subscription for the subscriber gets nothing and "
        "pays nothing. Refreshes every 2 s."
    ),
    "push_subscriptions": (
        "This application's CAMARA subscriptions in this environment, one row each: seeded, or created through the "
        "subscriptions API. A subscription ends when it is deleted, reaches its maximum events or expires, and the "
        "partner is told (subscription-ended)."
    ),
    "partner_callback": (
        "The partner's side of a push, played by the partner sink. Fail the next two callbacks and the "
        "emission service retries (1, 5, 30 s) until they are acknowledged; fail every one and the retries exhaust: "
        "the delivery dead letter, one exception per callback outage. A transport failure never changes what was "
        "decided, and nothing unacknowledged is billed."
    ),
    "delivery_health": (
        "The last day's deliveries by outcome: acknowledged, retrying, held for governance (the consent feed behind), "
        "suppressed (not authorized at that moment: never billed) and in the dead letter. The emission service's line "
        "is its heartbeat."
    ),
    "emission_service": (
        "The emission service watches the fact records and governs every push at the moment of emission, with one "
        "receipt per delivery. It is a deterministic service: no model on the path."
    ),
    "delivery_transport": (
        "Where the event went, every attempt with the partner's HTTP status, and every state the delivery passed "
        "through. Retries resend the same event; the decision behind it doesn't change."
    ),
    "scenario_3": (
        "Publishes a dealer-channel SIM change for the test subscriber. The fact lands like scenario 1, and every "
        "application subscribed to that subscriber gets its own delivery, governed at that moment, with its own receipt (Fan-out)."
    ),
    "trace_dimensions": (
        "Every call and delivery writes one receipt, in the same operation as the decision, and it is never "
        "updated. Five independent dimensions: authorization, readiness, result, transport and rating. A stale "
        "source is a readiness fact, never an authorization denial."
    ),
    "dim_authorization": "PERMIT or DENY, with reasons (entitlement, legal basis, quota, schema) and the policy version applied.",
    "dim_readiness": (
        "How complete the data was: the source's watermark age against the product's objective, the as-of of each "
        "fact used, and the source lag, signed and never clamped."
    ),
    "dim_result": "Whether the product executed, and the status of the data it answered from.",
    "dim_transport": "What reached the buyer: HTTP status and error code, or the callback's acknowledgement, with attempts.",
    "dim_rating": (
        "What it costs: rated, not rated, pending, or non-billable test. Sandbox, denied and unexecuted calls are "
        "never billed; the schema enforces it."
    ),
    "story_source": (
        "Source systems emit through their standard doors: provisioning events, network exposure monitoring, "
        "consent webhooks. The estate scenarios start here."
    ),
    "portfolio_join": (
        "Products, buyers, grants and source dependencies live as documents in the same MongoDB database as the facts "
        "they govern, so this page is a handful of reads, not a reconciliation across systems. The systems of record "
        "remain the sources of truth; the gateway holds the product-scoped state and governance facts."
    ),
    "kpi_products": (
        "Count of product definitions in the products collection, by lifecycle status. Status tells the truth at every "
        "step: nothing is live before the service that serves it runs."
    ),
    "kpi_applications": (
        "Applications in the buyers registry. The route (direct or via a partner) and the attribution basis are "
        "separate facts; a downstream bank's name is only shown where the registry maps it."
    ),
    "kpi_grants": (
        "Active grants by environment. Sandbox grants are test-only: usable before a production entitlement, and "
        "never billable, which rating enforces rather than the UI."
    ),
    "kpi_sources": (
        "Each connected source's data age against its objective. A source that isn't connected isn't counted."
    ),
    "watermark": (
        "Completeness watermark: how far through its source each dependency's processor has got. A running "
        "processor with Kafka offset lag 0 is complete through now, so a quiet source is current. Behind or "
        "stopped, it is complete only through its last checkpoint, and the age grows. Measured per dependency, "
        "never as a median across sources. Distinct from as_of (fact time) and source_lag_ms (arrival). A source "
        "that is not connected yet is never counted as not current: an absence is not a breach, so the portfolio "
        "counts only connected sources and lists the rest as not yet connected."
    ),
    "status_lifecycle": (
        "draft → validated → sandbox → certified → live → retired (or quarantined). Each step names what moves it "
        "forward; the deploy-time portfolio and the current truth sit side by side."
    ),
    "contract_mode": (
        "standard-locked: fields fixed to the imported CAMARA definition. extension: the standard plus a declared, "
        "versioned extension block; the extra fields are operator extensions, not CAMARA. operator-defined: no "
        "CAMARA contract."
    ),
    "attention": (
        "Operational exceptions (ingest rejections, watermark breaches, delivery dead-letters) are kept apart from "
        "workflow tasks (products waiting for their next status). They need different people."
    ),
    "assistant": (
        "Read-only by construction: the agent has no connection string, and its only data path is the MongoDB MCP "
        "server with --readOnly. Answers cite receipt ids. Agents act around the deterministic path, never on it."
    ),
    "route_attribution": (
        "Organisation, partner, application and principal are four facts, kept apart. The callback is the "
        "CSP-visible destination: an application routed via a partner is reached through the partner's callback, "
        "and that boundary decides what the CSP can see."
    ),
    "studio": (
        "Products are documents: a new product is a catalog entry built from registry fields, not a deployment. "
        "The flexible document model adds a product's fields without a migration; JSON Schema validates the "
        "contract in CI."
    ),
    "product_line": (
        "One catalog entry per tier, grouped by line: each tier has its own address, price, freshness behaviour and "
        "receipts, and the Studio composes and shows them together. A new product on an API the gateway already serves "
        "is a catalog entry, written by the desk; the console only asks."
    ),
    "registry": (
        "Stage 0: every field the gateway ingests, the rule it leaves under (direct, derive-only, restricted), the products "
        "that read it, and whether its data is flowing. A field that flows but that nothing reads is an opportunity: "
        "a product can be composed from it in minutes."
    ),
    "compose_line": (
        "Three tiers of effort: a product on a served API is minutes (a catalog entry); a new API is one contract import "
        "and one adapter, once; new data is one source and one pipeline extension, once. An adapter is the operation's "
        "meaning (\"a device change within maxAge\"), written once per API."
    ),
    "studio_steps": (
        "Six steps, one page each: Product, Sources, Contract, Policy, Offer, Release. Each save goes to the desk, the "
        "only writer of products, and becomes an entry in the product line's history. The rail keeps what is decided in view."
    ),
    "before_validate": (
        "What the composition still lacks. Validate (on Release) checks these and more: the contract compiles, every "
        "source's pipeline is deployed and current, and data is flowing."
    ),
    "extension_candidates": (
        "What a premium tier may add to the CAMARA standard, declared by the API's adapter: the as-of, the data status "
        "(with its watermark age when STALE) and the receipt reference. They are marked as operator extensions on the "
        "wire, never silently added."
    ),
    "operator_defined": (
        "A product CAMARA hasn't standardised: exactly the selected registry fields, each in a form its registry entry "
        "allows, through one generic endpoint. Its OpenAPI is generated from the product and labelled: not a CAMARA API."
    ),
    "offer": (
        "Each tier's promise, side by side: price, unit and freshness behaviour. Currency is physics, disclosure is "
        "honesty, guarantee is a product: standard answers best effort; premium marks every answer with its data status "
        "and is billed; a buyer may choose to be refused when the facts are stale, never billed. One record, three "
        "price points. The freshness objective itself is Policy's: an operational setting, not a commercial one."
    ),
    "access": (
        "Beyond the sandbox, access is a grant document, and every one is made at the desk and kept in the product line's "
        "history. Preproduction: an application asks from its workspace; the request waits here as a pending, test-only "
        "grant until the operator approves it; then it answers for the whitelisted numbers only, never billed. Production: "
        "the operator grants an application a live tier with a quota and a rating, and its calls are rated per the Offer. "
        "A partner's order (TMF931) makes the same grant through its own door. A reset to the baseline withdraws what a "
        "session granted, unless the product line was kept."
    ),
    "scenario_8": (
        "The operator's own retail channel asks whether a customer's address can get fiber. The gateway checks the "
        "in-store assistant's grant, asks an external fiber-availability source at that moment (the system of record for the fiber "
        "inventory), and answers with the nearest terminal and its free ports from that source's occupancy. It "
        "stores the receipt, never the inventory: the receipt names the inventory's generation and how old it was, and "
        "keeps a hash of the request, never the address. Proximity only: not a promise of service or an installation date."
    ),
    "scenario_7": (
        "Alpenmarkt, a retailer, buys connectivity for its stores through the gateway. The gateway checks Alpenmarkt's "
        "grant, that the site is its own, its quota and the area's capacity budget, then asks the fulfilment layer, "
        "which holds the network's inventory and decides whether it can deliver. Munich Marienplatz can; Hamburg Altona "
        "can't meet the till's latency, so the customer is told which target, and the receipt keeps the network's own "
        "reasons. Then the Saturday rush: one till at the open store is boosted (CAMARA Quality on Demand) for a duration "
        "the layer grants. A number no store of Alpenmarkt's holds is refused before the layer is asked. Every step is a "
        "receipt; nothing is decided by a model."
    ),
    "sites": (
        "Alpenmarkt's own registered stores, each with its latest order in this environment. The order's state is the "
        "declared outcome the customer was given (active, not feasible, cancelled); when a site can't meet a target the "
        "customer is told which of its own targets, never the network's inventory. The layer's reasons are on the "
        "receipt. One order per site and environment: a second is refused before the layer is asked. A store's tills "
        "are registered with it, so a till is at the buyer's own active store or it isn't."
    ),
    "sessions": (
        "A session is a boost for one till at an open store: a profile, a duration, effective on request. It belongs to "
        "its store's order and ends as the fulfilment layer answers: when the buyer ends it, when the duration the layer "
        "granted has passed (the gateway has no timer: it asks the layer when the session is read), or when its store is "
        "cancelled. Each end is its own receipt, and the session's unit of capacity returns once. Until delivery is "
        "measured, a session is not billed."
    ),
    "fulfilment_layer": (
        "Where the network's side of an action product is decided. The gateway never decides feasibility or admission: "
        "the layer does, deterministically, and the gateway holds the commercial capacity budget above it. The layer is "
        "the IBN network-automation platform, which the gateway calls through the fulfilment interface; admission stays "
        "deterministic on the fulfilment side, and agents act around it, never inside it. Every "
        "receipt names the layer that decided. A layer that doesn't answer "
        "is a transport failure, never an authorization denial."
    ),
    "action_receipt": (
        "An action receipt records the event (a site order, a session's start or end), the outcome the buyer was given, "
        "what was promised, and what the fulfilment layer said, verbatim. The layer's reasons name its inventory, so they "
        "are on the receipt, in this trace, and never on the wire: the buyer's response carries a declared outcome only. "
        "Like every receipt it is append-only: a later end of a session is a new receipt."
    ),
    "partner_orders": (
        "An application routed through a channel partner is bought for by the partner. The partner orders a live "
        "product for it through TMF931, the GSMA Open Gateway's ordering API, at the operator's ordering door; the order "
        "is decided at once (the offering is live, the application is the partner's, the purpose is the product's, and "
        "no production grant is held) and makes the production grant, origin tmf931 and the order's id, rated per the "
        "Offer with the partner on every receipt. The partner's listener is told the order's state. The order is the "
        "partner's act."
    ),
    "studio_history": (
        "Every decision about the product line (composed, edited, validated, promoted, kept, deleted), with its actor and time, "
        "from product_events: written once, never rewritten, like receipts. The assistant reads it too."
    ),
    "freshness": (
        "An operator extension: CAMARA defines no freshness SLA for state APIs (maxAge is a look-back window). "
        "Best effort always answers, with the as-of on the receipt. Answer marked always answers and, beyond the "
        "objective, says so: dataStatus STALE and the watermark age. Refuse if stale, the buyer's choice on its "
        "grant, refuses with 503 DATA_FRESHNESS_UNAVAILABLE rather than answer stale. Either way it is a readiness "
        "outcome, never an authorization denial. Separately, if the consent feed is behind, no product answers "
        "(503 UNAVAILABLE) until it can vouch the legal basis is still in force: the subscriber's protection."
    ),
    "treatment": (
        "The registry decides eligibility before the pipeline exists. Direct fields may be exposed; derive-only "
        "fields may feed a derived fact but never leave raw; restricted fields (identifiers, hashes) are never "
        "selectable."
    ),
    "exc_processor_stopped": (
        "The processor that projects this source into the fact record is stopped, so the source is complete only "
        "through its last checkpoint and its data age grows. Ingest is paused outside working sessions to save "
        "cost, and an operator resumes it; the console is read-only. One exception per root cause: the data age rides on the "
        "stop as its consequence, not as a second row. Nothing is lost: on restart the processor resumes from its "
        "checkpoint and the idempotent merge skips anything already applied."
    ),
    "exc_watermark_breach": (
        "The processor is running but behind: Kafka offset lag is above zero and the data is older than the "
        "product's freshness objective. Answers say so (dataStatus STALE) or, where the buyer chose to, are refused "
        "(503 DATA_FRESHNESS_UNAVAILABLE): a readiness outcome, never an authorization denial."
    ),
    "exc_ingest_dlq": (
        "Events the ingest pipeline held back, with the control that stopped them: an envelope it doesn't "
        "understand, or a subscriber with no fact record (there is no fact without a legal basis). They wait in a "
        "MongoDB collection, queryable like any other data, rather than being dropped."
    ),
    "exc_oplog_window_low": (
        "Change-stream consumers can resume exactly only within the oplog window. Below a day, an overnight outage "
        "would force a restart from now, and the arrivals in between would not be observed."
    ),
    "exc_delivery_dead_letter": (
        "Deliveries that exhausted their retries. They are grouped under the outage that caused them: one "
        "exception per callback outage, with the affected deliveries listed under it."
    ),
    "exc_delivery_retrying": (
        "Deliveries whose callback failed (5xx or no answer) and that are retrying on their bounded schedule: 1, 5 and "
        "30 seconds. One exception per failing callback."
    ),
    "exc_freshness_hold": (
        "Deliveries held for governance: the consent feed is beyond its objective while the record says granted, so the "
        "gateway can't vouch the legal basis is still in force. They are re-evaluated when the feed is current, never "
        "sent unauthorized; past five minutes they are counted as over their bound."
    ),
    "exc_awaiting_promotion": (
        "A product whose next lifecycle step is waiting on the service that serves it. Status tells the truth: "
        "nothing is promoted to live before its answer or emission path runs."
    ),
    "exc_contract_pin_pending": (
        "The product's CAMARA definition has not been imported and pinned yet. Contracts are copied from the "
        "CAMARA release, never typed, so the product stays in draft until then."
    ),
    "exc_grant_expiring": "An active grant reaches its end date within two weeks; renew it or let it lapse deliberately.",
    "exc_fulfilment_integration": (
        "Quality on Demand is fulfilled by the IBN network-automation platform, which the gateway calls through the "
        "fulfilment interface. Admission stays deterministic on the fulfilment side; agents act around it, never "
        "inside it."
    ),
    "offset_lag": (
        "How many events the processor has not yet read from its Kafka topic. Zero means it has read everything "
        "published so far, so a quiet source is current."
    ),
    "last_message": "When the processor last read an event from this source.",
    "processor_state": (
        "The Atlas Stream Processing processor that projects this source: started, stopped, or not yet deployed. "
        "Ingest is paused outside working sessions to save cost."
    ),
    "deployment_open": (
        "The data model, change streams and aggregation are MongoDB's and run wherever MongoDB runs; Stream "
        "Processing is the Atlas piece of this demo. The operator's own monitoring can reuse queries/*.json; we feed "
        "it, we don't replace it."
    ),
    "agents_fleet": (
        "Every agent that calls the gateway is a named principal under its application (and its partner): its own "
        "client secret, kept hashed; a token of ten minutes for one application, one environment and one purpose; "
        "and its own receipts. The fleet here is six scripted agents in their own process, calling over MCP or "
        "REST on a cadence while this page is open."
    ),
    "agents_identity": (
        "Who is acting, proven: the token names the agent, the application it acts for, the environment and the "
        "purpose, signed by the gateway (ES256, its public key at /.well-known/jwks.json). The caller on every "
        "receipt comes from the principal's type, never from the request."
    ),
    "agents_policy": (
        "What it may do, decided at every call in a fixed order: suspended, environment, purpose, the "
        "application's grant, the agent's own allow-list (it only narrows the grant), the agent's rate limit, the "
        "grant's quota. Suspend takes effect on the agent's next call, whatever token it holds, with a receipt. "
        "Suspend and restore are the desk's; the console only asks."
    ),
    "agents_observability": (
        "What it is doing: its own calls, read from the receipts by principal, answered or refused with the "
        "reason the receipt records (the wire says only PERMISSION_DENIED). Refreshed every two seconds."
    ),
    "agents_evidence": (
        "Proof of what happened: each receipt names the agent, its token, the door (MCP and the tool, or REST) and "
        "the caller's trace id; the credential history records every token issued and refused, every suspension, "
        "policy change and rotation. Both are append-only: a suspension ended by the baseline stays on record."
    ),
    "agents_call_now": (
        "One call by this agent, now, from its own process with its own token: its request (the token named, "
        "never shown), the governed answer, the round trip it measured and the gateway's own time."
    ),
    "agents_run": (
        "The fleet at load for 60 s, about 25 calls a second against this console's one answer service, each agent as "
        "itself; the rogue works through its script (outside its allow-list, another purpose, the wrong environment, "
        "past its own rate limit). Suspend it mid-run and its next calls are refused. The proof at 50 a second, across "
        "three gateway replicas, is the fleet check."
    ),
    "agents_register": (
        "An agent registered under an application: one purpose, its environments, an allow-list (it only narrows the "
        "application's grants) and a rate limit. The desk makes its credential and delivers the secret to the agent's "
        "secret store, machine to machine; it is never shown. Rotate secret keeps the previous one for a grace window; "
        "a compromise rotation ends it at once, after the agent is suspended. The production path is private_key_jwt: "
        "no shared secret at all."
    ),
    "mcp": (
        "MCP on the answer service itself, not a wrapper: the agent's token is checked here and passed to nothing "
        "(MCP's no-passthrough rule). tools/list is the agent's own catalog; every tools/call runs the same "
        "governed path as REST and leaves a receipt with the tool's name."
    ),
    # Settlement
    "settlement_assistant": (
        "The operator's own agent reads this ledger too. It reads as its own identity, a read-only Atlas service account"
        ", and its code narrows that to the gateway's ledger. It"
        " isn't governed by the gateway: it never calls it."
    ),
    "settlement_chargeback": (
        "The operator's own channels buy its products too. Their production answers are rated like any "
        "customer's, then charged to the channel's cost centre instead of invoiced: real usage, kept out of "
        "revenue."
    ),
    "settlement_freshness": (
        "Every answer says how fresh its data is. A stale answer that was marked and still served is rated like "
        "any other; a call refused for freshness (or not answered for another reason, like a source timing out) "
        "is never billed. This row shows both."
    ),
    "settlement_lines": (
        "Every call is a receipt, and every receipt lands on one of five settlement lines, never two: customer revenue (our "
        "customers' applications, direct or through a partner), internal chargeback (the operator's own channels,"
        " to their cost centres), console calls and harness calls (tests, never billed: the presenter's and the live "
        "checks'), and the agent fleet. Only production answers are rated; refusals and test traffic are counted,"
        " never priced."
    ),
    "settlement_partners": (
        "Revenue from the applications a partner brings is shared with the partner. The share is a parameter on "
        "the partner's own document, configured for the demo, not a market figure; the operator keeps the rest. "
        "Direct customers have no share."
    ),
    "settlement_products": (
        "The same calls by product: how much each was called, answered, refused, and what it earned from "
        "customers."
    ),
    "settlement_refusals": (
        "Why calls were refused, by the reason on their receipts. A refusal with two reasons counts under each. "
        "Each bar opens the refused receipts."
    ),
    "settlement_rollups": (
        "The figures come from usage rollups: a view of the receipts rebuilt every minute by one aggregation in "
        "MongoDB, to a cut-off a minute back. The receipts are the ledger; the rollups can be dropped and rebuilt"
        " from them at any time, and a harness check recounts them, receipt by receipt, to zero differences."
    ),
}


# The trace's plain captions: one sentence under each dimension's chip, built from the
# receipt's own fields, never reconstructed. One value of every enum the receipt schema allows has its sentence here,
# and a test fails when the schema gains a state without one.
CAPTIONS = {
    "authorization": {
        "PERMIT": "Allowed: the grant, the legal basis and the quota all held at this moment.",
        "DENY": "Refused before anything was answered.",
    },
    "reason": {
        "ENTITLEMENT": "No grant for this product in this environment",
        "LEGAL_BASIS": "No legal basis on record for this subscriber and purpose",
        "QUOTA": "Quota used up for its window",
        "SCHEMA": "The request did not match the product's contract",
        "LINE_NOT_WHITELISTED": "That number is not on the test allow-list",
        "ENVIRONMENT": "The token belongs to another environment",
        "PURPOSE": "The token's purpose does not match the product's",
        "SUSPENDED": "The calling identity is suspended",
        "PRINCIPAL_SCOPE": "Outside the products this identity may call",
        "RATE_LIMIT": "Too many calls from this identity (rate limit)",
        "CAPACITY": "Capacity budget full",
    },
    "readiness": {
        "FRESH": "Fresh: every feed this answer relies on was current at the decision.",
        "STALE_USABLE": "Behind, but within the product's objective: answered, with the age on the receipt.",
        "OBJECTIVE_BREACHED": "Beyond the product's freshness objective: the receipt records how far.",
        "HELD": "Held: the delivery waited for the consent feed to catch up before it was decided.",
    },
    "dependency": {
        "current": "up to date",
        "behind": "behind: its newest event is older than its objective allows",
        "stopped": "stopped: nothing is arriving",
        "not_deployed": "not connected to a pipeline",
        "unknown": "its age could not be read",
    },
    "result": {
        "EXECUTED": "Answered.",
        "NOT_EXECUTED": "Nothing was executed: the call was refused or did not go ahead.",
        "INDETERMINATE": "The outcome is not known: the source did not answer.",
    },
    "data_status": {
        "CURRENT": "the data was current.",
        "STALE": "the data was behind its objective, and the answer said so.",
    },
    "transport": {
        "RESPONDED": "The answer reached the caller.",
        "CALLBACK_ACKED": "The partner's endpoint acknowledged the delivery.",
        "CALLBACK_FAILED": "The partner's endpoint did not acknowledge; the delivery is retried, never re-decided.",
        "TIMEOUT": "No answer came back in time.",
        "NOT_ATTEMPTED": "Nothing was sent: the decision came before any transport.",
    },
    "rating": {
        "RATED": "Billed to the customer",
        "NOT_RATED": "Not billed: the delivery was never acknowledged.",
        "PENDING": "Rating is still to be done.",
        "NON_BILLABLE_TEST": "Not billed",
        "INTERNAL_CHARGEBACK": "Charged to an internal cost centre, not to a customer",
    },
    # What a legal-basis refusal meant, from legal_basis x legal_basis_status.
    # Keys: "<basis>.withdrawn", "expired" (any basis) and "absent". A granted entry has no sentence: the refusal is elsewhere.
    "legal_basis": {
        "legitimate_interest.withdrawn": "The subscriber objected to processing for {purpose} (legitimate interest), version {v}",
        "consent.withdrawn": "The subscriber withdrew consent for {purpose}, version {v}",
        "contract.withdrawn": "The contract covering {purpose} has ended, version {v}",
        "expired": "The {basis} for {purpose} has expired, version {v}",
        "absent": "No legal basis on record for {purpose}",
    },
}

PURPOSE_WORDS = {"dpv:FraudPreventionAndDetection": "fraud prevention", "dpv:ServiceProvision": "service provision"}


def _lower(text: str) -> str:
    return text[:1].lower() + text[1:]


def legal_basis_caption(receipt: dict) -> str | None:
    """The sentence for a receipt whose legal basis stood withdrawn, expired or absent (None: no status, or granted)."""
    status, basis = receipt.get("legal_basis_status"), receipt.get("legal_basis")
    if status not in ("withdrawn", "expired", "absent"):
        return None
    template = CAPTIONS["legal_basis"].get("expired" if status == "expired" else "absent" if status == "absent" else f"{basis}.{status}")
    if not template:
        return None
    purpose = PURPOSE_WORDS.get(receipt.get("purpose")) or "this purpose"
    return template.format(purpose=purpose, basis=(basis or "").replace("_", " "), v=receipt.get("legal_basis_version"))


def reasons_text(reasons: list | None, receipt: dict | None = None) -> str:
    """The refusal's own words, one phrase per reason: 'Capacity budget full'. A LEGAL_BASIS reason says what the basis
    was doing when the receipt records it."""
    g4 = legal_basis_caption(receipt) if receipt else None
    phrases = [g4 if (r == "LEGAL_BASIS" and g4) else CAPTIONS["reason"].get(r, str(r)) for r in reasons or []]
    return "; ".join(phrases[:1] + [_lower(x) for x in phrases[1:]])


def dependency_caption(state: str | None) -> str | None:
    return CAPTIONS["dependency"].get(state) if state else None


def caption(dimension: str, receipt: dict) -> str | None:
    """The plain sentence under one dimension of one receipt, from the receipt's own fields (None when there is none)."""
    from services.dashboard.fmt import age

    auth, ready, result, transport, rating = (receipt.get(k) or {} for k in ("authorization", "readiness", "result", "transport", "rating"))
    if dimension == "authorization":
        decision = auth.get("decision")
        if decision == "DENY":
            return reasons_text(auth.get("reasons"), receipt) or CAPTIONS["authorization"]["DENY"]
        return CAPTIONS["authorization"].get(decision)
    if dimension == "readiness":
        state = ready.get("state")
        if not state:  # refused (or ended) before the data layer was asked: nothing vouches for the age of its data
            why = f" (refused earlier: {_lower(reasons_text(auth.get('reasons'), receipt))})" if auth.get("decision") == "DENY" and auth.get("reasons") else ""
            if receipt.get("kind") == "action":
                return f"Freshness not vouched for: the network layer wasn't asked{why}, so the age of its data is unknown."
            return f"Freshness not vouched for: no data was read{why}, so the age of the data is unknown."
        text = CAPTIONS["readiness"].get(state)
        if state in ("STALE_USABLE", "OBJECTIVE_BREACHED") and ready.get("watermark_age_ms") is not None and ready.get("objective_ms"):
            text += f" Data was {age(ready['watermark_age_ms'])} old against an objective of {age(ready['objective_ms'])}."
        elif state == "HELD" and ready.get("held_ms") is not None:
            text += f" Held for {age(ready['held_ms'])}."
        return text
    if dimension == "result":
        state = result.get("state")
        text = CAPTIONS["result"].get(state)
        status = CAPTIONS["data_status"].get(result.get("data_status"))
        return f"{text[:-1]}, and {status}" if state == "EXECUTED" and status else text
    if dimension == "transport":
        return CAPTIONS["transport"].get(transport.get("state"))
    if dimension == "rating":
        state = rating.get("state")
        text = CAPTIONS["rating"].get(state)
        if state == "RATED" and rating.get("amount") is not None:
            return f"{text}: {rating['amount']} {rating.get('currency') or ''} {(rating.get('unit') or '').replace('_', ' ')}.".replace("  ", " ")
        if state == "RATED":
            return text + "."
        if state == "NON_BILLABLE_TEST":
            if receipt.get("environment") != "production":
                return f"{text}: {receipt.get('environment')} traffic is for testing."
            return f"{text}: " + ("the call was refused." if auth.get("decision") == "DENY" else "nothing was answered.")
        if state == "INTERNAL_CHARGEBACK":
            return f"{text}{': ' + rating['cost_centre'] if rating.get('cost_centre') else ''}."
        return text
    return None
