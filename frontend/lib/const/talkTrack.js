// Info wizard content: three tabs per page — What you're seeing · How it works · Why MongoDB.
// Text is drawn from explain.py (via explain.json) and the talk track; nothing here claims what isn't built.
// A page without its own track would use the console-level one; every page has its own.
import EXPLAIN from "@/lib/const/explain.json";
import { CONCLUSION } from "@/lib/const/content";

const CONSOLE = [
  {
    heading: "What you're seeing",
    content: [
      {
        heading: "Agent Gateway: Agent Ready Network As A Service",
        body:
          "An operator's exposure platform built as a product factory on a MongoDB operational data layer. Events leave telco systems through their standard doors, become product-scoped fact records stamped with source time, and are sold as products that are governed at the moment of use.",
      },
      {
        heading: "Where to start",
        body: [
          "Portfolio & customers: what the operator sells, who buys it, and whether the data behind it is current.",
          "Product studio: a product is a definition — a contract, a purpose and an allow-list of fields.",
          "Each application's workspace: what it may use, under which rules, and the evidence for every call.",
          "Operations: what needs attention, and how current each source is.",
        ],
      },
    ],
  },
  {
    heading: "How it works",
    content: [
      { heading: "One write per event", body: EXPLAIN.one_write },
      { heading: "Two clocks, both real", body: EXPLAIN.two_clocks },
      { heading: "The product-scoped fact record", body: EXPLAIN.fact_record },
    ],
  },
  {
    heading: "Why MongoDB",
    content: [
      { heading: "One data layer", body: EXPLAIN.portfolio_join },
      { heading: "Deployment-open", body: EXPLAIN.deployment_open },
    ],
  },
];

// `/` Portfolio & customers — talk track at 0:00 (say-lines, why, how).
const PORTFOLIO = [
  {
    heading: "What you're seeing",
    content: [
      {
        heading: "The operator's console for its network data products",
        body:
          "Seven products: the SIM Swap family (the standard CAMARA product, a richer tier and the event subscription), Device Swap, Consent Info, and the action family, Quality on Demand and QoS Profiles. The statuses are truthful: validated means the data path exists and the answer service serves it; draft means its contract isn't imported yet; nothing claims live until it answers a call.",
      },
      {
        heading: "Where to look",
        body: [
          "Site connectivity and Quality on Demand: the action products. The IBN network-automation platform is their fulfilment layer, called through the fulfilment interface; admission stays deterministic on its side.",
          "The products panel: pick an environment, then a product line; its tiers, what it relies on and a sample response drawn from the product's allow-list, from the same preview the Studio uses.",
          "Source systems and data age: each source's age, measured from the two stamps on its facts.",
          "Customers and applications: who buys these products, through which channel, has its own page, from the menu.",
        ],
      },
    ],
  },
  {
    heading: "How it works",
    content: [
      { heading: "One page, a handful of reads", body: EXPLAIN.portfolio_join },
      {
        heading: "Exceptions and data age",
        body: [
          "Exceptions are computed per request, one per root cause: a stopped processor is one row, not two.",
          EXPLAIN.watermark,
        ],
      },
      { heading: "Statuses", body: EXPLAIN.status_lifecycle },
    ],
  },
  {
    heading: "Why MongoDB",
    content: [
      {
        heading: "The family, not the product",
        body:
          "Operators launch in families, and today each product costs a per-API integration. Here, one pipeline per source system feeds every product that source will ever carry: adding a product is a registry selection and a catalog entry.",
      },
      { heading: "The product-scoped fact record", body: EXPLAIN.fact_record },
      { heading: "Deployment-open", body: EXPLAIN.deployment_open },
    ],
  },
];

// `/studio` Product studio — talk track at 4:00.
const STUDIO = [
  {
    heading: "What you're seeing",
    content: [
      {
        heading: "A product is a definition, not a deployment",
        body:
          "The contract preview is the response body an application receives. The standard fields are locked to the imported CAMARA specification (r3.3, pinned). The highlighted fields — channel, as-of, the receipt reference — are the operator's extension, labelled as such: richer delivery of the same fact, never enriched data.",
      },
      {
        heading: "How to demo",
        body: [
          "SIM Swap (premium): pick POST /retrieve-date, then POST /check above the response body.",
          "Select the as_of.sim_changes row: its detail opens below — source, allowed purposes, the CAMARA field it serves.",
          "SIM Swap Subscriptions: the preview becomes the event a subscriber receives.",
          "Device Swap: a product whose contract isn't imported yet says so.",
        ],
      },
    ],
  },
  {
    heading: "How it works",
    content: [
      { heading: "Contract modes", body: EXPLAIN.contract_mode },
      { heading: "The registry decides first", body: EXPLAIN.treatment },
      { heading: "Freshness as a product term", body: EXPLAIN.freshness },
      {
        heading: "Next",
        body:
          "The write path — compose, validate, promote to sandbox, test, promote to production — lands as a six-step studio.",
      },
    ],
  },
  {
    heading: "Why MongoDB",
    content: [{ heading: "Products are documents", body: EXPLAIN.studio }],
  },
];

// `/app/[id]` an application's workspace — talk track at 6:00.
const WORKSPACE = [
  {
    heading: "What you're seeing",
    content: [
      {
        heading: "One application, governed per environment",
        body:
          "Six facts kept apart in the header: organisation, application, the principal that authenticated, the route, why the CSP attributes the call to the organisation, and the callback it would deliver to. Under it, policy per product for this application: purpose, legal basis, the freshness objective — required means the product refuses rather than answers stale — quota and rating. The product's status and the grant's status are separate things.",
      },
      {
        heading: "How to demo",
        body: [
          "Northstar: Production, then SIM Swap (premium) in the product list.",
          "Sandbox (2): two test-only grants, rated non-billable test. The sandbox runs the real pipeline against synthetic subscribers from a reserved number range.",
          "Run single event: a SIM change for Ana (the default subscriber). Open the subscriber's record, then watch the receipt land in the ledger.",
          "Alpenmarkt, sandbox: Run single event orders Munich Pasing, boosts a till at Munich Marienplatz for five minutes, then tries a number no store holds: the same answer as a stranger, receipted, the network not asked.",
          "Meridian Fraud Screening (via Lattice Exchange): SIM Swap (standard) from Lattice's orders; its agent's occasional premium ask is refused for entitlement, and the refusal kept as a receipt.",
        ],
      },
    ],
  },
  {
    heading: "How it works",
    content: [
      { heading: "Grants", body: EXPLAIN.entitlement },
      { heading: "Product rules, resolved at request time", body: EXPLAIN.policy_context },
      { heading: "The five dimensions of a receipt", body: EXPLAIN.trace_dimensions },
      { heading: "Scenarios", body: EXPLAIN.scenarios },
      { heading: "Actions: order, boost, receipt", body: EXPLAIN.scenario_7 },
      { heading: "The fulfilment layer", body: EXPLAIN.fulfilment_layer },
    ],
  },
  {
    heading: "Why MongoDB",
    content: [
      { heading: "Kept apart, read together", body: EXPLAIN.workspace_header },
      { heading: "The layer's words stay on the receipt", body: EXPLAIN.action_receipt },
      { heading: "The assistant stays off the answer path", body: EXPLAIN.assistant },
    ],
  },
];

// `/subscriber/[hash]` the subscriber view — talk track at 2:00 (the live moment).
const SUBSCRIBER = [
  {
    heading: "What you're seeing",
    content: [
      {
        heading: "One fact record, live",
        body:
          "Ana's product-scoped fact record: the number at the edge beside the hash the store holds, the legal basis per purpose, each fact family with its source time and merge time, and her SIM changes. Run a scenario from a workspace and the new row lands here in about a second, without reloading.",
      },
      {
        heading: "What to point at",
        body: [
          "The identity card: the number never enters the bus or the record — the store holds the hash.",
          "Source lag: source time to landed fact, two real clocks — the source's and the cluster's.",
          "Answers and deliveries about this subscriber: every receipt about Ana, from the answer service and the emission service.",
        ],
      },
    ],
  },
  {
    heading: "How it works",
    content: [
      { heading: "One write per event", body: EXPLAIN.one_write },
      { heading: "Two clocks", body: EXPLAIN.two_clocks },
      {
        heading: "Live, without polling",
        body:
          "A change stream on this record pushes each change to the page as a server-sent event; the page re-reads the record and highlights the new row. Source events are projected into the layer by a stream processor as they happen; change streams drive everything that reacts.",
      },
    ],
  },
  {
    heading: "Why MongoDB",
    content: [
      { heading: "The product-scoped fact record", body: EXPLAIN.fact_record },
      { heading: "Numbers at the edge, hashes in the store", body: EXPLAIN.edge_vs_store },
    ],
  },
];

// `/operations` — talk track at 2:00 (say-lines, why, how).
const OPERATIONS = [
  {
    heading: "What you're seeing",
    content: [
      {
        heading: "What needs attention, and how current each source is",
        body:
          "Exceptions first, filtered into operations (the pipeline and its sources) and product workflow (promotions, contracts, integrations). Then one card per source system: its state, its data age against an objective, and the processor that feeds it. A source that isn't connected yet says so; an absence is never shown as a breach.",
      },
      {
        heading: "Where to look",
        body: [
          "Data age: how far the pipeline has reliably processed, against an objective. It is measured on every fact.",
          "Each exception names its objective, the products it affects, who owns it and what happens next.",
          "Delivery health stays empty until subscription products send events.",
          "Open diagnostics for the site engineer's view: lag on two clocks and the dead-letter queue.",
        ],
      },
    ],
  },
  {
    heading: "How it works",
    content: [
      { heading: "Exceptions", body: EXPLAIN.attention },
      { heading: "Data age", body: EXPLAIN.watermark },
      { heading: "Offset lag", body: EXPLAIN.offset_lag },
    ],
  },
  {
    heading: "Why MongoDB",
    content: [
      { heading: "One data layer", body: EXPLAIN.portfolio_join },
      { heading: "Deployment-open", body: EXPLAIN.deployment_open },
    ],
  },
];

// `/ops` Diagnostics — talk track at 8:00.
const DIAGNOSTICS = [
  {
    heading: "What you're seeing",
    content: [
      {
        heading: "The site engineer's view",
        body:
          "Two clocks, one chart each; cold, late and induced-downtime arrivals drawn as their own points, never averaged in; rejected events as queryable documents. Arrivals are recorded while the lag observer runs, so the charts show the events you trigger.",
      },
      {
        heading: "Where to look",
        body: [
          "The status strip: the processor, its message counts and offset lag, and whether the deployed pipeline matches the repo.",
          "Lag over time: per-bucket percentiles as segments, every arrival as a point.",
          "The narrative subscriber: the number at the edge beside the hash in the store, and what a receipt will record.",
          "Dead-letter queue: each rejection names the control that stopped it; select one for its envelope.",
        ],
      },
    ],
  },
  {
    heading: "How it works",
    content: [
      { heading: "Two clocks", body: EXPLAIN.two_clocks },
      { heading: "Percentiles", body: EXPLAIN.percentiles },
      { heading: "The cold path", body: EXPLAIN.cold_path },
      { heading: "Dead-letter queue", body: EXPLAIN.dlq },
    ],
  },
  {
    heading: "Why MongoDB",
    content: [
      { heading: "One write per event", body: EXPLAIN.one_write },
      { heading: "Deployment-open", body: EXPLAIN.deployment_open },
    ],
  },
];

// `/architecture` — the two diagrams and the component-ownership table.
const ARCHITECTURE = [
  {
    heading: "What you're seeing",
    content: [
      {
        heading: "Two views of one system",
        body: [
          "The storytelling view: the operator keeps its systems, events leave through their standard doors, and the gateway turns them into governed, receipted products that applications call directly or through an aggregator.",
          "The technical reference: Kafka, Atlas Stream Processing, the fact record and change streams, with deterministic services on the request and emission paths.",
          "Component ownership: for each part of an operator's estate, whether the gateway leaves it alone, sits beside it, replaces it or introduces it.",
        ],
      },
    ],
  },
  {
    heading: "How it works",
    content: [
      { heading: "One write per event", body: EXPLAIN.one_write },
      { heading: "The product-scoped fact record", body: EXPLAIN.fact_record },
    ],
  },
  {
    heading: "Why MongoDB",
    content: [
      { heading: "One data layer", body: EXPLAIN.portfolio_join },
      { heading: "Deployment-open", body: EXPLAIN.deployment_open },
    ],
  },
];

// Keyed by route: "/" matches only the landing page (it has no top bar); other keys also match their sub-paths.
const AGENTS = [
  {
    heading: "What you're seeing",
    content: [
      {
        heading: "Every agent calling the gateway, by identity, policy, observability and evidence",
        body:
          "The table is the fleet: each agent under its real organisation and application, its purpose, its environments, its door (MCP or REST) and what it is doing now. Select one to see who it is, what it may do, its own calls and the evidence they left.",
      },
      {
        heading: "Where to look",
        body: [
          "Suspend an agent: within seconds its own calls turn to refusals, each with a receipt that says SUSPENDED. Restore it and it answers again.",
          "Call now: one call by that agent from its own process, with its round trip and the gateway's own time.",
          "Credential history: every token it was given or refused, and every decision the operator made about it.",
          "Run single event keeps working while an agent is suspended: the presenter calls as itself, not as the agent.",
        ],
      },
    ],
  },
  {
    heading: "How it works",
    content: [
      { heading: "Identity", body: EXPLAIN.agents_identity },
      { heading: "Policy", body: EXPLAIN.agents_policy },
      { heading: "MCP", body: EXPLAIN.mcp },
      { heading: "Evidence", body: EXPLAIN.agents_evidence },
    ],
  },
  {
    heading: "Why MongoDB",
    content: [
      {
        heading: "One read per question",
        body:
          "The agent, its application, its grants, its receipts and its credential history are documents in one data layer. The policy check on every call is one read of the principal and its application; this page is two indexed reads for the whole fleet.",
      },
      {
        heading: "Append-only evidence",
        body:
          "Receipts and credential events are inserted once and never updated: the record of who did what, under which decision, outlives the state it describes.",
      },
    ],
  },
];

const AGENTS_ABOUT = [
  {
    heading: "What you're seeing",
    content: [
      {
        heading: "Why agents are governed at the network gateway",
        body:
          "Operators are opening network APIs to AI agents. This page explains what the gateway does about it, pillar by pillar, with the ledger's own live counts, and what the demo proves: the last fleet check's results. The live fleet is on the Agents page.",
      },
      {
        heading: "Where to look",
        body: [
          "The four pillars: each with what the gateway does and what the ledger holds now.",
          "What the demo proves: the fleet under load, every receipt attributed, quotas exact, suspension from the next call.",
          "What it doesn't claim: said as plainly as what it does.",
        ],
      },
    ],
  },
  {
    heading: "How it works",
    content: [
      { heading: "Identity", body: EXPLAIN.agents_identity },
      { heading: "Policy", body: EXPLAIN.agents_policy },
      { heading: "Evidence", body: EXPLAIN.agents_evidence },
    ],
  },
  {
    heading: "Why MongoDB",
    content: [
      {
        heading: "The gateway keeps no state of its own",
        body:
          "Identity, policy, quotas and receipts are documents in MongoDB, so any number of gateway replicas answer any call, and a quota stays exact across them: one atomic update per call.",
      },
      {
        heading: "The record outlives the state",
        body:
          "Receipts and credential events are inserted once and never updated: a suspension ended stays on record, and every call can be traced to the agent and the token that made it.",
      },
    ],
  },
];

const SETTLEMENT = [
  {
    heading: "What you're seeing",
    content: [
      {
        heading: "Who owes what, to whom, per product",
        body:
          "Governed calls become a settlement: customer revenue by partner and application, the partner's share, internal chargebacks by cost centre, and simulated and fleet calls kept apart. Every figure opens the receipts it was counted from.",
      },
      {
        heading: "Where to look",
        body: [
          "The five settlement lines: every call on exactly one.",
          "Customer revenue by partner, then application, with the partner's configured share.",
          "Rated answers by freshness disclosure, and refusals by reason.",
        ],
      },
    ],
  },
  {
    heading: "How it works",
    content: [
      { heading: "The five settlement lines", body: EXPLAIN.settlement_lines },
      { heading: "Usage rollups", body: EXPLAIN.settlement_rollups },
      { heading: "Freshness", body: EXPLAIN.settlement_freshness },
    ],
  },
  {
    heading: "Why MongoDB",
    content: [
      {
        heading: "The settlement is built where the ledger lives",
        body:
          "One aggregation pipeline groups the day's receipts and merges the result into a collection, every minute, in the database: no export, no separate billing store, no stream processor to pay for.",
      },
      {
        heading: "Rebuildable, so provable",
        body:
          "The receipts are the ledger and never change; the rollups are a view of them. Drop them and rebuild, and the same figures come back; recount the receipts and every figure reconciles.",
      },
    ],
  },
];


// The demo's own "Tell me more!" (with the architecture diagram of the Key Takeaways page). The same three
// tabs on every page the face shows (the customers page, each application, Key Takeaways); the pages' own tracks below stay for the
// pages the face hides. `[[1]]` in a body is the step's green number, as the page titles draw it. The "Why MongoDB" tab is written in the same style.
const DEMO = [
  {
    heading: "What You're Seeing",
    content: [
      { heading: "Monetizing Network Intelligence", body: "Seizing the opportunity of Network Intelligence as a Service depends on unifying fragmented sources into a single data layer that supports richer products while minimizing operational overhead. In this demo, you’ll learn how MongoDB helps telecom operators build this unified operational data layer (ODL)—a reusable foundation that turns existing network assets into paid enterprise services." },
      { heading: "Why is this Needed", body: "With core connectivity revenue stagnating, capturing beyond-the-core opportunities is vital for telecom operators. However, capturing that monetization opportunity requires overcoming critical data layer challenges." },
      { body: "The facts, permissions and commercial rules needed for data products and services sit across fragmented silos. To launch products quickly, operators often rely on vertical integrations and rigid mediation layers. For example, when a customer triggers a SIM swap check, the API gateway—or exposure platform—orchestrates multiple runtime lookups: pulling entitlements from BSS, checking consent stores, and reading subscriber state from core functions like the NEF, UDM, and HSS, or narrow endpoint caches. While this handles isolated lookups, it creates heavy runtime overhead and puts signaling pressure on core infrastructure as traffic scales." },
      { body: "Even more critically, bespoke pipelines do not generalize across a product roadmap. Evolving basic lookups into richer products and services—like continuous fraud alerting, real-time Quality on Demand (QoD), and scheduled capacity reservations—requires fundamentally different data workflows. Instead of simple request-response reads, the backend must handle live event streams, real-time telemetry checks, and stateful session tracking. Building a separate stack for each tier is costly, and leaves IT teams maintaining brittle pipelines. To scale monetization, CSPs need an ODL that protects the network core while consolidating operational context across silos into one reusable foundation." },
      { heading: "What You'll See in the Demo", body: "To see how a unified ODL changes network API economics, we will follow a telecom operator in their journey to expand their enterprise portfolio across three categories, each a monetization opportunity:" },
      { body: ["Premium Value Added Products", "Subscription-based Notification Products", "Action APIs"] },
      { heading: "How To Demo", body: "Click through the different customer applications in the following order, and follow the steps [[1]] through [[4]] on each page." },
      { heading: "1. Northstar Bank: Premium Value Added Products and Subscription-based Notification Products", body: "How a telecom provider can grow their existing catalog of request-based data products by adding in detail from different source systems connected to the ODL, and how the ODL can enable each of those products to be turned into subscription-based notification products." },
      { heading: "2. Alpenmarkt Retail: Quality on Demand Action API", body: "How a telecom provider can use the ODL, unified documents and change stream-based event-driven architecture to support Point of Use Quality on Demand, enabling network quality upgrades without overloading underlying source systems." },
    ],
  },
  {
    heading: "How It Works",
    content: [
      { image: { src: CONCLUSION.image, alt: CONCLUSION.alt } },
      { heading: "Unified Documents", body: "Three core unified documents colocated in the ODL give the gateway all the data needed to send API outputs and govern their use:" },
      { heading: "1. Subscriber Documents", body: "Using MongoDB’s document model, related intelligence lives together in a unified subscriber document—holding SIM-change events with timestamps and channels alongside device observations and network status. As BSS, core network, and device systems emit updates, Atlas Stream Processing continuously ingests and projects those changes into subscriber profiles in real time." },
      { heading: "2. Product Definition Documents", body: "The product's requirements (purpose, legal basis, freshness objective) and the output fields the product answers with. As new fields need to be added, or existing fields updated, no complex pipelines or schema changes are required: changes are made to this document." },
      { heading: "3. Grant Documents", body: "A grant is one application's entitlement to one product in one environment, with its purpose, quota and rating profile. It is a document beside the product it governs, checked at every answer and emission, ensuring governance per call without stitching across multiple source systems at answer time." },
      { heading: "Five-dimensional Runtime Receipts", body: "Every call and delivery writes one receipt, in the same operation as the decision, and it is never updated. Five independent dimensions: authorization, readiness, result, transport and rating. Everything needed for future audit and dispute management in one document per answer." },
      { heading: "Event-Driven Architecture", body: "Because subscription grants and customer policies already sit alongside subscriber profiles in MongoDB, telecom operators avoid building separate alerting engines. MongoDB Change Streams emit real-time notifications whenever unified subscriber documents update. A lightweight notification service reacts to each change event, resolves active subscriptions and governance rules in a single lookup, and queues tailored webhook payloads. This allows operators to define actions to be triggered on source system updates, such as triggering a Subscription-based alert output, without developing new infrastructure." },
    ],
  },
  {
    heading: "Why MongoDB",
    content: [
      { heading: "One document model for the whole product", body: "Subscriber state, product definitions and customer grants live as colocated documents in one store, so the gateway answers with a single query instead of stitching lookups across BSS, consent stores and the core at request time. A new field, or a new product, is a change to a document: no schema migration, and no new integration stack." },
      { heading: "Streams in, change streams out", body: "Atlas Stream Processing keeps the subscriber documents current from the operator's own source systems, and MongoDB Change Streams turn each update into the trigger for alerts and session events, resolving subscribers, subscriptions and rules from the same store. There is no separate alerting engine, rule engine or message-routing tier to build, run and keep consistent." },
      { heading: "Telemetry, state and receipts on one platform", body: "Session documents with automated lifecycle expiration and the append-only receipt ledger sit beside the subscriber and product documents, and a full deployment adds time series collections for streaming network telemetry such as cell load. Eligibility, headroom and governance are checked in one pass before any network resource is committed, so external demand never becomes load on the network core." },
      { heading: "A foundation that extends", body: "The same documents, pipelines and governance carry from request-based products to subscriptions to action APIs, and on to scheduled capacity reservations, with new attributes added alongside existing structures. Each new offer reuses what is already built. The real measure of network API success is how quickly new products reach market, and how little repeated engineering it takes to serve them." },
      { heading: "Governed, auditable and ready for agents", body: "Governance is checked at every answer and emission and recorded as a receipt, in the same operation. The ledger assistant reads those receipts read-only through the MongoDB MCP Server, and no model sits on the request or emission path. The same data layer is ready for the agents that operators will serve and use." },
      { heading: "Deployment-open", body: "The pattern runs on MongoDB Atlas, on premises or in the operator's own cloud, so the data layer follows the operator's sovereignty and deployment choices rather than constraining them." },
    ],
  },
];

// the application page's own track, kept for a face that shows it again: the demo's track below replaces it on the face
export const ARCHIVED_TRACKS = { WORKSPACE };

const BY_PAGE = { "/customers": DEMO, "/conclusion": DEMO, "/app": DEMO, "/portfolio": PORTFOLIO, "/studio": STUDIO, "/subscriber": SUBSCRIBER, "/operations": OPERATIONS,
  "/ops": DIAGNOSTICS, "/architecture": ARCHITECTURE, "/agents": AGENTS,
  "/agents/about": AGENTS_ABOUT, "/settlement": SETTLEMENT };

export function talkTrackFor(pathname) {
  // the longest matching prefix: /agents/about has its own track, /agents/… the Agents view's
  const key = Object.keys(BY_PAGE).filter((prefix) => pathname === prefix || (prefix !== "/" && pathname.startsWith(`${prefix}/`)))
    .sort((a, b) => b.length - a.length)[0];
  return key ? BY_PAGE[key] : CONSOLE;
}
