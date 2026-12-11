// ARCHIVED: the earlier six-page landing (introduction, today, direction, estate, gateway, watch),
// replaced by the three-step landing. Kept as source, rendered by nothing;
// its text file is services/dashboard/data/archive/landing_text_2026-11-09.json (a test keeps
// the two equal).
import { NAME, SHORT } from "./content.js";

const link = (text, href) => ({ text, href });
const bold = (text) => ({ text, bold: true });

// -- 1. Landing page (/), six pages --------------------------------------------------------------------------------
export const LANDING_ARCHIVE = {
  skip: "× Skip",
  pages: [
    {
      id: "introduction",
      heading: NAME,
      visual: {
        caption: "The gateway in the middle: the operator's systems on the left, customers on the right, MongoDB beneath.",
        lanes: [
          ["Provisioning", "Exposure function", "Consent", "Network"],
          ["Agent Gateway"],
          ["A bank", "An insurer", "A retailer", "An online platform"],
        ],
        base: "MongoDB operational data layer",
      },
      visualSrc: "/intro/page-1.svg",
      blocks: [
        { p: ["The agent gateway is a cross domain middleware layer that unifies core network telemetry, operational business and subscriber identity into an underlying MongoDB ODL to create, expose and govern telco data products (like sim-swap, quality on demand and others) for use across industries- from banks to retail stores."] },
        { p: ["Data products, their usage receipts and subscriber records are stored as richly nested JSON objects using MongoDB’s document model, with Atlas Stream Processing keeping the ODL in sync with siloed source systems (HLR/HSS/UDM, EIR, CRMs and others)."] },
        { p: ["When these source systems are updated (eg: a sim-swap happens), these nested documents and the synced ODL allow CSPs to push data products out to customers without needing real-time cross-domain joins across fragmented silos."] },
        { p: ["By applying TMForum’s zero-trust Identity, Policy, Observability and Evidence (IPOE) framework, the gateway delivers real-time telecom data ready for autonomous agentic consumption."] },
      ],
    },
    {
      id: "today",
      heading: SHORT,
      next: "Forward",
      visual: {
        caption: "Current state end to end: the external customer, an aggregator (optional), the operator's API management and its systems, and back; plus the direct path, customer to CSP.",
        lanes: [
          ["External customer"],
          ["Aggregator (optional)", "Developer portal"],
          ["API management", "The operator's systems"],
        ],
        base: "Direct path: customer ↔ CSP",
      },
      visualSrc: "/intro/page-2.svg",
      blocks: [
        { p: ["Today, customer application enrollment is spread across direct developer portals and external aggregator paths (Aduna, Vonage and others). This creates redundant onboarding, validation and provisioning cycles that lead to runtime governance challenges- rate limits, usage quotas, and order policies vary between single enterprises and aggregator streams. The agent gateway presents a unified entry point for both direct enterprise and aggregator connections, providing a single pane of glass view of all customers and their usage across the entire data product portfolio."] },
        { p: ["Legacy relational databases that power telco source systems struggle with high-velocity queries from external customers. Pulling from various source systems and locking multiple disparate tables simultaneously to compose a data product output creates database contention and risks operational systems. By leveraging the document model, fragmented telco data becomes single, self contained nested documents compiled on the ODL, isolating heavy external traffic from core network infrastructure."] },
      ],
    },
    {
      id: "direction",
      heading: SHORT,
      panelTitle: "Industry direction",
      columns: [
        { title: "Open APIs", body: ["Over 200 companies, operators among them (",
          link("AT&T, Deutsche Telekom, China Telecom", "https://www.fierce-network.com/telecom/at-t-dt-china-telecom-throw-support-behind-tm-forum-s-open-apis"),
          "), have signed TM Forum's ", link("Open API Manifesto", "https://www.tmforum.org/open-api-manifesto"),
          ", pledging to build on its Open APIs. Those include the ",
          link("Operate APIs that GSMA and TM Forum now certify together", "https://www.gsma.com/solutions-and-impact/gsma-open-gateway/?p=43680"),
          " for Open Gateway."] },
        { title: "AI-Native Blueprint", body: [
          link("TM Forum launched its first three projects at MWC in March 2026", "https://www.tmforum.org/news-insight/newsroom/tm-forum-advances-ai-native-blueprint-with-launch-of-first-core-operational-projects-for-ai-at-scale"),
          ", developed with members including AT&T, Verizon, T-Mobile and Telstra. One, Data Products Lifecycle Management, defines governed, discoverable data products, with data contracts, that AI agents can use safely without human intervention."] },
        { title: "IPOE agent governance", body: [
          link("TM Forum Catalyst C26.0.933, \"Zero-trust agents for Autonomous Networks\"", "https://inform.tmforum.org/research-and-analysis/proofs-of-concept/if-you-cannot-trust-the-agent-you-cannot-scale-autonomy"),
          ", frames agent governance as IPOE: Identity (verify who is acting), Policy (control what is allowed), Observability (see what each agent does) and Evidence (prove what actually happened)."] },
      ],
      blocks: [
        { p: ["Why do gateways like this exist? To open up catalogs of data products operators can't easily offer today, to get them to market faster, and to govern with authority how they and the subscriber data behind them are used. Why does the industry care enough to solve it today?"] },
        { ul: [
          [bold("Basic APIs are becoming commoditised."), " When every operator sells the same yes/no through the same aggregators, it fetches a yes/no's price. The premium goes to whoever adds freshness and proof, and only the operator holds the sources to add them."],
          [bold("The need got sharper, across industries."), " ",
            link("Unauthorised SIM swaps in the UK rose 1,055% in 2024", "https://www.cifas.org.uk/newsroom/huge-surge-see-sim-swaps-hit-telco-and-mobile"),
            ", to almost 3,000 cases, and a bank must refund an ",
            link("unauthorised payment by the next business day", "https://www.legislation.gov.uk/uksi/2017/752/regulation/76"),
            ", so a swap it misses is its own loss. Online platforms use SIM Swap against ",
            link("password-reset fraud", "https://developer.orange.com/apis/sim-swap"), "; UK operators launched ",
            link("age-verification APIs", "https://www.gsma.com/newsroom/press-release/uk-mobile-operators-launch-age-verification-and-anti-fraud-apis-through-gsma-open-gateway-initiative/"),
            " as online age checks arrive; ",
            link("insurers check a claimant's location through the network", "https://www.telefonica.com/en/communication-room/blog/what-solutions-does-open-gateway-technology-bring-to-insurance-financial-services/"),
            " rather than spoofable GPS."],
          [bold("The callers are becoming machines."), " ",
            link("GSMA warns", "https://www.gsma.com/solutions-and-impact/gsma-open-gateway/when-ai-agents-come-calling-will-your-network-be-ready/"),
            " that AI agents will call network APIs at high frequency and won't behave like humans. ",
            link("TM Forum's AI-Native Blueprint", "https://www.tmforum.org/news-insight/newsroom/tm-forum-advances-ai-native-blueprint-with-launch-of-first-core-operational-projects-for-ai-at-scale"),
            " asks for data products agents can discover and use safely. Governance has to hold per call, not per contract."],
        ] },
        { p: ["These are problems important enough to become core TM Forum roadmap items. You can begin solving them today."] },
      ],
    },
    {
      id: "estate",
      heading: SHORT,
      visual: {
        caption: "The tech estate as silos, each with its own copy and clock; the bank's SIM Swap question fans out to provisioning and consent.",
        lanes: [
          ["Provisioning · its own copy · its own clock", "Consent platform · its own copy · its own clock"],
          ["API management", "Exposure function", "CRM", "Billing"],
          ["The bank's SIM Swap question"],
        ],
        base: "Clock skew between the silos",
      },
      visualSrc: "/intro/page-3.svg",
      blocks: [
        {"cols": [["Scenario: A Banking application querying SIM card swap and swap channel millions of times/month.", "At the Telco: Direct proxy-to-core UDM/HSS query, decoupled from CRM.", "Outcome: The output is a boolean True/False. Channel output missing."], ["Scenario: A retail store requests increased uplink on a PoS terminal", "At the Telco: Customer support request, manual QoS profile update, BSS update to a premium plan", "Outcome: Manual process with days-weeks lead time and multiple human touchpoints."]]},
        {"rule": true},
        {"p": ["With the agent gateway, things change. High-velocity SIM swap queries read unified JSON subscriber profile documents from the ODL instead of hitting core network registries, enriching the payload with retail channel context. The store’s PoS terminal can trigger an automated quality-on-demand request with a fixed duration, applying dynamic billing without human tickets or lead time."], "center": true},
      ],
    },
    {
      id: "gateway",
      heading: SHORT,
      next: "Watch it work",
      // The slide's SVG export, sanitised and never redrawn. Its text is outlined, so the
      // caption is the alt text: what the slide says (the reference architecture). The lanes show only if
      // the image is missing.
      visual: {
        caption: "Agent Gateway: Agent-Ready NaaS Platform, a reference architecture, read from left to right. CSP source systems (the core network and RAN through the NEF and SCEF, OSS, consent, BSS) feed ingestion: the standard doors, the notification receiver, CDC connectors and Kafka, and Atlas Stream Processing. Ingestion fills the MongoDB operational data layer for network APIs, which holds the document model, aggregation and $merge, change streams and Atlas Agent Engine, and offers unified documents, governance per answer, proof, metering and intelligence, and the data product factory. The data product portfolio (request or pull, subscription or push, and action) goes out through the CSP's API gateway to consumers: aggregators, through a channel partner, and external customers, directly. Below sit the CSP's applications (billing and settlement, analytics, regulator, DPO and dispute desks, customer support) and its fulfilment and access services (intent-based networking, TMF931 product ordering, the MongoDB MCP Server and the gateway's MCP endpoint).",
        lanes: [
          ["CSP source systems"],
          ["Ingestion"],
          ["MongoDB operational data layer for network APIs"],
          ["Data product portfolio"],
          ["CSP API gateway"],
          ["Consumers"],
        ],
        base: "CSP applications, and fulfilment and access services",
      },
      visualSrc: "/intro/reference-architecture.svg",
      fullSize: "Open full size",
      blocks: [
        { p: ["That's where the MongoDB ODL comes in. The document model lets data in different formats live together in one document. Each subscriber has one product-scoped fact record holding only what the catalog sells or a governance decision needs: SIM changes with their channel, device changes, call forwarding, roaming, and the legal basis per purpose. It's projected at ingest (a 29-field order notification becomes a six-field entry), so it isn't a copy of the sources, or of everything the operator knows about the subscriber."] },
        { p: ["The real-time requirement is met by two mechanisms:"] },
        { ul: [
          [link("Atlas Stream Processing", "https://www.mongodb.com/docs/atlas/atlas-stream-processing/overview/"), " reads each source's Kafka topic and merges every event into the record in one write. It drops a repeated event, appends, trims the window measured from source time, sorts, and stamps the source time (as_of) and the cluster time (merge_time)."],
          [link("Change streams", "https://www.mongodb.com/docs/manual/changeStreams/"), " on the record drive everything that reacts: the pushes, the live views and the lag measurements, each resuming exactly where it stopped."],
        ] },
        { p: ["Adding a source is one more stream processor: a pipeline definition, not an integration project, and the same document holds its facts beside the others. Every new source opens the way to new data products. It comes out of the box with MongoDB, where today each new API is built per API, per operator."] },
        { p: ["And the ODL gives every source one clock to be measured against. Each fact keeps the time it was true at its source, and MongoDB stamps the moment it landed, inside the same write. So every answer can state, per source, how current it is right then, and mark or refuse the answer when a source falls behind."] },
      ],
    },
    {
      id: "watch",
      heading: SHORT,
      next: "Enter gateway",
      caption: "Every call here is a real call to the gateway, governed and receipted like any other. The first button publishes a SIM change at its source.",
      // Three customer cards, each with product tiles; a tile makes a real call (components/landing/WatchItWork.js), except
      // the first, which publishes one SIM change so the bank's two products have a swap to answer
      cards: [
        { id: "northstar", title: "Northstar Bank · Fraud Prevention App", kind: "external customer", tiles: ["sim-swap-event", "sim-swap", "sim-swap-premium"] },
        { id: "alpenmarkt", title: "Alpenmarkt · Store connectivity", kind: "external customer", tiles: ["site-connectivity", "qod"] },
        { id: "retail", title: "Operator retail · In-store assistant", kind: "internal customer", tiles: ["fiber"] },
      ],
      tiles: {
        "sim-swap-event": "A SIM swap at a retail store",
        "sim-swap": "SIM Swap",
        "sim-swap-premium": "SIM Swap Premium",
        "site-connectivity": "Site connectivity",
        qod: "QoD",
        fiber: "Fiber availability",
      },
    },
  ],
};
