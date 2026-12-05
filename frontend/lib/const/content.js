// The demo flow's on-screen copy, keyed by page. Links are `{ text, href }`
// (external sources only, opened in a new tab by `Rich`), emphasis `{ text, bold: true }`; a paragraph is a list of
// strings and those parts. A diagram's `diagramSrc` / `visualSrc` is a generated SVG;
// its spec is the image's alt text, and the placeholder boxes (`Diagram`) if the image is ever missing.

export const NAME = "Agent Gateway: Agent Ready Network As A Service";
export const SHORT = "Agent Gateway";

const link = (text, href) => ({ text, href });
const bold = (text) => ({ text, bold: true });

// -- 1. Landing page (/), three steps --------------------------------------
// Step 1 is one scene in three states (opportunity, next-gen, unified), step 2 the architecture slide with its text,
// step 3 "Watch it Work". The earlier six-page version is archived in landing-archive.js. The text beside the scene
// and the slide is read from services/dashboard/data/landing_text.json on every request; LANDING_TEXT below is the
// fallback and must equal that file (a test keeps them equal). The scene's boxes and wires: gateway-story.js.
export const SLIDE_CAPTION =
  "Agent Gateway: Agent-Ready NaaS Platform, a reference architecture, read from left to right. CSP source systems (the core network and RAN through the NEF and SCEF, OSS, consent, BSS) feed ingestion: the standard doors, the notification receiver, CDC connectors and Kafka, and Atlas Stream Processing. Ingestion fills the MongoDB operational data layer for network APIs, which holds the document model, aggregation and $merge, change streams and Atlas Agent Engine, and offers unified documents, governance per answer, proof, metering and intelligence, and the data product factory. The data product portfolio (request or pull, subscription or push, and action) goes out through the CSP's API gateway to consumers: aggregators, through a channel partner, and external customers, directly. Below sit the CSP's applications (billing and settlement, analytics, regulator, DPO and dispute desks, customer support) and its fulfilment and access services (intent-based networking, TMF931 product ordering, the MongoDB MCP Server and the gateway's MCP endpoint).";

export const LANDING = {
  skip: "× Skip",
  steps: ["Data Product Opportunity", "Architecture", "Watch it Work"],
  // step 1's three states, in order; its buttons move to the next
  states: ["opportunity", "nextgen", "unified"],
  buttons: { opportunity: "Create Next-Gen Data Products", nextgen: "Tap to unify your silos", unified: "Next: How MongoDB's data layer works" },
  pages: [
    { id: "story", heading: NAME },
    {
      id: "architecture",
      heading: NAME,
      next: "Watch it Work",
      // The slide's SVG export, sanitised and never redrawn. Its text is outlined, so the
      // caption is the alt text: what the slide says (the reference architecture).
      visual: { caption: SLIDE_CAPTION },
      visualSrc: "/intro/reference-architecture.svg",
    },
    {
      id: "watch",
      heading: NAME,
      next: "Enter Gateway Console",
      // One customer at a time: a button each on the left, the selected
      // customer's scenario, tiles, request and response, receipt and the gateway's round trip on the right, and the
      // explainer under them. A tile makes a real call (components/landing/WatchItWork.js), except the first of the
      // bank's, which publishes one SIM change so its two products have a swap to answer. `step` tiles are cyan, `product`
      // tiles lilac. Customer 3's text is aspirational.
      customers: [
        {
          id: "northstar",
          name: "Northstar Bank",
          icon: "bank",
          scenario: [bold("The Bank's fraud prevention application"), " needs to ", bold("verify SIM details"), " while processing a transaction."],
          required: [bold("Recent SIM Swap occurrence"), " and ", bold("Swap Channel"), ", plus when the ", bold("device"), " last changed and whether the subscriber is ", bold("roaming"), "."],
          tiles: [
            { id: "sim-swap-event", label: "Trigger SIM Swap at Retail Store", kind: "step" },
            { id: "sim-swap", label: "SIM Swap (CAMARA standard)", kind: "product" },
            { id: "sim-swap-premium", label: "SIM Swap (Operator Enhanced)", kind: "product" },
          ],
          today: "API gateway orchestrates multi-silo queries across consent platforms, network nodes and BSS stores to calculate the swap timestamp. High volume query traffic to core systems and relational platforms creates operational risks and risks breaching bank SLAs during peak hours. Adding more silos and platforms to query chain magnifies risks- so no CRM is connected, SIM swap channel is excluded from output.",
          withMongo: [
            "Single ", bold("indexed read"), " to the ODL pre-aggregates identity, network state, and BSS operations into subscriber-specific documents containing all data API responses need. Insulates core and production database engines from external traffic spikes while maintaining product SLAs. Connecting CRM to ODL lets SIM swap channel data coexist in the subscriber document, presenting opportunity for higher-margin operator enhanced premium SIM Swap product. The same document holds the last device change and the roaming status, so the premium answer carries them too.",
          ],
        },
        {
          id: "alpenmarkt",
          name: "Alpenmarkt Retail",
          icon: "cart",
          scenario: [bold("Alpenmarkt's store systems"), " need ", bold("reduced latency on cellular point-of-sale terminals"), " in their storefronts for Black Friday sales."],
          required: ["Change to QoS profile: ", bold("higher priority and reduced PoS latency"), " per location, for a defined time period."],
          tiles: [
            { id: "site-connectivity", label: "Open Alpenmarkt Store", kind: "step" },
            { id: "qod", label: "Quality on Demand", kind: "product" },
          ],
          today: "Alpenmarkt IT submits formal corporate change requests weeks in advance to provision specialized priority tiers. Telco NOC engineers update terminal QoD profiles to dedicated Enterprise APNs. Manual update of BSS to reflect new plan. Static Physical Resource Block (PRB) are placed on local cell towers for the Black Friday weekend to avoid SLA breaches, risking performance degradation for surrounding subscribers on the same sector.",
          withMongo: [
            "Unified, document-centric data layer brings network telemetry, scheduling policy, and CRM accounts into a single data fabric, collapsing multi-silo validation and billing states into a single ", bold("indexed read"), ". The ODL can then serve as the source of truth for BSS updates, and for Intent-Based Networking engines to fulfil autonomously. This allows the retailer's software to dynamically trigger CAMARA QoD sessions on a schedule or based on till activity. Dynamic fulfillment ensures SLA compliance while reducing risk to surrounding subscriber performance.",
          ],
        },
        {
          id: "retail",
          name: "CSP Retail Store",
          icon: "tower",
          scenario: ["A ", bold("CSP Retail Store assistant"), " is serving a customer who wants a home broadband connection, and needs to ", bold("confirm fiber and port availability"), " at the customer address."],
          required: ["Customer Address ", bold("coordinate lookup against GIS database"), " to find nearest fiber distribution point, with ", bold("lookup against network inventory"), " for port availability at FDP."],
          tiles: [{ id: "fiber", label: "Fiber Availability", kind: "product" }],
          today: "The retail sales interface performs cross-silo queries between geographic databases and a commercial Serviceability Registry to qualify a customer's address. This Serviceability Registry frequently relies on batch exports to sync physical port activations from the network inventory. This data drift causes sales agents to sell \"serviceable\" fiber packages to new customers when the nearest terminal has already been physically filled—forcing technicians to abandon installations on-site, wasting expensive truck rolls, and driving customer churn.",
          withMongo: [
            "Unified, document-centric data layer flattens FDP locations and real-time port states, enabling a single indexed read, a native geospatial query against a coordinate index. Live field technician activations are asynchronously streamed into the ODL via real-time event buses like Apache Kafka. The ODL can thus enable Fiber Availability as a callable API, reducing data drift on the answer and consequent operational overhead. In case of on-field abandonment, the API transaction receipts provide an immutable comprehensive record that blocks counter-level double-bookings and audits replication drift to eliminate wasted truck rolls.",
          ],
        },
      ],
      customerLabel: "Customer:",
      scenarioLabel: "Scenario:",
      requiredLabel: "Required from CSP:",
      explainerBar: "How does this work?",
      explainerTitle: "How does this work today?",
    },
  ],
};

export const LANDING_TEXT = {
  opportunity: {
    heading: "Monetizing operational intelligence is a multi-million revenue opportunity for Telecom CSPs.",
    blocks: [
      { p: ["Telecom providers are exploring differentiated intelligence/data services, beyond standard network APIs. A few key challenges stand in the way:"] },
      { ul: [["Data fragmentation across silos"], ["Risk to operational systems from external request traffic"], ["Rise of agentic callers, requiring identity and governance enforcement per call"]] },
    ],
  },
  unified: {
    heading: "With a unified data layer, telecom CSPs can overcome these hurdles.",
    blocks: [
      { ul: [["Unify OSS and BSS data in real time to enable high-margin premium data services"], ["Offload query traffic from core systems"], ["Unify subscriber and customer context for governed, auditable transactions in modern AI workloads"], ["Enable event-based alerting"]] },
    ],
  },
  architecture: {
    heading: "The Gateway ODL",
    blocks: [
      { p: ["An Operational Data Layer built on MongoDB allows CSPs to turn fragmented network assets into a portfolio of data products while insulating core operational systems."] },
      { ul: [["Unified subscriber documents through the document model"], ["Per-customer identity and usage policies"], ["Real-time sync with operational source systems enables event-driven architecture"]] },
      { p: ["With that, new monetization opportunities emerge through new data product catalogs:"] },
      { ul: [["Operator-defined premium products, adding detail to existing CAMARA standard shapes"], ["Subscription-based notification products, for proactive alerting"], ["Action APIs like Quality on Demand, opening network capabilities as a service"]] },
    ],
  },
};

// -- 1b. The landing's three slides ---------------------
// The landing is three static slides: The problem, The solution, Explore the solution. No call, no backend, no processors.
// The copy is the slides' own, as designed (the slide SVGs carry their words in a bitmap, so it was read from a
// rendering); the heading's and the copy's parts are strings and `{ text, bold }`, a block is `{ p }`, `{ h }` or `{ ul }`.
// Each slide's picture is a clean vector, sanitised (public/landing/). Skip,
// on every slide, and Launch Demo on the last open the Fraud Prevention App, in production. The earlier landing's content
// above (LANDING, LANDING_TEXT) belongs to GatewayStory and WatchItWork, kept in the tree and unreferenced.
export const DEMO_START = "/app/app-northstar-fraud?env=production";

export const SLIDES = {
  skip: { label: "Skip ×", href: DEMO_START },
  previous: "← Previous",
  continue: "Continue ▸",
  steps: ["The problem", "The solution", "Explore the solution"],
  slides: [
    {
      id: "problem",
      heading: [bold("Monetizing operational intelligence is a multi-million revenue opportunity, but the data is stuck in fragmented systems.")],
      image: "/landing/problem.svg",
      crop: 80,  // the empty ground above the drawing, in the vector's 960 x 540 units (measured): the copy levels with the drawing, not the blank
      alt: "Six industries (finance, retail, healthcare, media, automotive and insurance) need data that sits in siloed telco core systems: the core network (NEF, UDM, HSS, PCF), RAN and telemetry, device inventory, consent stores, BSS and CRM. Reaching it takes complex joins, custom integrations and load on the core systems.",
      copy: [
        { p: ["Unifying data is ", bold("hard, costly, and risky for live operations"), ", and keeping those systems in sync is overhead that ", bold("stops teams from innovating"), ". At the same time, more people and AI agents want this data, so it needs ", bold("governance at scale"), "."] },
        { h: "Why act now?" },
        { p: ["Core connectivity ", bold("revenues are stagnating"), ". Operators need to ", bold("safely monetize operational intelligence"), " through agent-ready APIs, ", bold("without overloading core systems"), "."] },
      ],
    },
    {
      id: "solution",
      heading: ["One ", bold("real-time, AI-ready, governed layer:"), " Operational Data Layer (or ", bold("ODL"), ")"],
      image: "/landing/solution.svg",
      crop: 66,
      lower: true,  // the copy and the pills start a little below the top of the picture, at the top of the drawing
      alt: "The operational data layer sits between source systems (core network, RAN and telemetry, device inventory, consent stores, BSS and CRM) and consumers. Source systems sync to it in real time; it holds the document data model, a unified query API, Atlas Stream Processing, change streams and Atlas Agent Engine; an API gateway serves enriched context bundles to consumers: fraud detection systems in financial services, point-of-sale connectivity in retail, live event connectivity in media and autonomous vehicle routing in automotive.",
      copy: [
        { p: [bold("Sits between your existing systems and everything that needs their data."), " Source systems stay as they are."] },
        { p: ["This architectural blueprint works for products across industries."] },
      ],
      pills: ["Unified documents", "Real-time Syncs", "Governed access"],
    },
    {
      id: "explore",
      heading: ["See it in action: ", bold("An agent-ready gateway for telecom operators.")],
      image: "/landing/explore.svg",
      crop: 91,
      alt: "Three data products and what makes each work. Enriched identity products (the premium SIM Swap) read a unified subscriber document. Subscription alerts rely on change streams and multi-tenant event management. Point-of-use Quality on Demand relies on capacity-aware admissions and stateful session lifecycles. All three sit on the MongoDB operational data layer: stream processing, the document model, change streams and time series.",
      copy: [
        { p: [bold("Let's see what an ODL looks like in a Telecom operator estate,"), " and the use cases it enables."] },
        { p: ["You'll explore:"] },
        { ul: [
          [bold("Enriched SIM swap:"), " a bank gets a richer fraud signal."],
          [bold("Subscription Alerts:"), " the bank receives that rich fraud signal without needing to ask."],
          [bold("Quality on Demand (QoD):"), " a retailer boosts its payment terminals in seconds, not weeks."],
        ] },
        { p: [bold("Watch for:"), " faster launches, protected core systems, every call governed and auditable."] },
      ],
      launch: "Launch Demo ▸",
    },
  ],
};

// -- 1c. Conclusion (/conclusion) -----------------------------------------
// The last page of the narrative: the Agent-Ready NaaS Platform diagram (public/landing/architecture.svg, sanitised), the
// closing paragraph and a link out to MongoDB's telecommunications page.
export const CONCLUSION = {
  headline: "The foundation for the next service, and the one after that",
  image: "/landing/architecture.svg",
  alt: SLIDE_CAPTION,
  body: ["MongoDB's unified operational data layer turns disconnected silos into a reusable foundation into paid enterprise services."],
  learnMore: "Learn more:",
  link: link("MongoDB for Telecommunications", "https://www.mongodb.com/solutions/industries/telecommunications"),
};

// -- 2. Side navigation and the top bar ----------------------------------------------------------------------------
export const NAV = {
  header: "Agent Gateway",
  headerSub: "console",
  items: [
    { id: "introduction", href: "/", label: "Introduction to the Gateway" },
    { id: "portfolio", href: "/portfolio", label: "Product portfolio" },
    // "Customers and apps" is a link and a group (the six applications under it): built in Shell
    { id: "studio", href: "/studio", label: "Product studio" },
    { id: "agents", href: "/agents", label: "Agents" },
    { id: "settlement", href: "/settlement", label: "Settlement" },
    { id: "operations", href: "/operations", label: "Operations" },
    // the last item of the face (lib/const/face.js)
    { id: "conclusion", href: "/conclusion", label: "Key Takeaways" },
  ],
  customers: { id: "customers", href: "/customers", label: "Customers and apps" },
  collapse: "Hide the menu",
  expand: "Show the menu",
  title: NAME,
};

// -- 3. Product portfolio (/portfolio) -----------------------------------------------------------------------------
export const PORTFOLIO = {
  title: "Product portfolio",
  sub: "What the operator sells, who buys it, and whether the data behind it is current.",
  standardPremium: {
    title: "What do standard, premium and subscription mean?",
    items: [
      { name: "Standard", body: ["the CAMARA answer as the spec defines it, under the operator's governance. Business value: the yes/no any channel can resell."] },
      { name: "Premium", body: ["the same answer plus what only the operator can add: the channel the SIM was changed through, when the device last changed, whether the subscriber is roaming, the as-of and how current it is, held to a freshness objective. Business value: the customer weighs the risk instead of guessing: a new SIM in a new device, abroad, is a different risk from a SIM changed at the care line. TM Forum: ",
        link("the AI-Native Blueprint's Data Products Lifecycle Management", "https://www.tmforum.org/news-insight/newsroom/tm-forum-advances-ai-native-blueprint-with-launch-of-first-core-operational-projects-for-ai-at-scale"),
        ", data products with contracts."] },
      { name: "Subscription", body: ["the operator tells the customer the moment something changes. Business value: the customer acts when the SIM or the device changes, or the subscriber starts roaming, not at its next check. Standard: ",
        link("CAMARA SIM Swap Subscriptions", "https://camaraproject.org/sim-swap-subscriptions/"), "."] },
    ],
  },
  odl: {
    title: "How does the ODL work?",
    body: ["Each source system publishes its changes to Kafka through its usual door. One ",
      link("Atlas Stream Processing", "https://www.mongodb.com/docs/atlas/atlas-stream-processing/overview/"),
      " pipeline per source merges each event into the subscriber's product-scoped fact record in a single write: a repeated event is dropped, the window is trimmed from source time, and the record is stamped with the source time (as_of) and the moment it landed (merge_time). Every product reads that one record, so the data age on this page is measured per source from those two stamps. ",
      link("Change streams", "https://www.mongodb.com/docs/manual/changeStreams/"),
      " on the record drive the pushes and the live views."],
    diagram: {
      caption: "Three sources, a Kafka topic and a stream processor each, one record per subscriber, and what reads it.",
      lanes: [
        ["Provisioning", "Exposure function", "Consent platform"],
        ["Kafka topic", "Kafka topic", "Kafka topic"],
        ["Stream processor", "Stream processor", "Stream processor"],
        ["subscriber_facts · one record per subscriber · as_of · merge_time"],
        ["Answers (request)", "Pushes (change streams)", "The data age on this page"],
      ],
    },
    diagramSrc: "/explainers/odl.svg",
  },
};

// -- 4. Customers and applications (/customers) --------------------------------------------------------------------
// Region labels and the explainer text.
export const CUSTOMERS = {
  title: "Customers and applications",
  sub: "Who buys, through which channel, which agents call for them, and what they're enrolled in.",
  runFleet: "Run the fleet (60 s)",
  runtime: "Runtime activity · all agents",
  channel: { direct: "direct", via_partner: "via", internal: "internal" },
  agentsLink: "Run the fleet from Customers and applications →",
  howAgentsCall: {
    title: "How do agents call the gateway?",
    body: ["Every agent is its own identity under a customer application. It gets its own credentials, asks the gateway for a token, and calls the same CAMARA APIs, over REST or as tools over MCP. On every call, the gateway checks who the agent is, what its application may use, and the agent's own narrower policy and per-minute rate limit. It then writes a receipt naming the agent, its application and partner, the purpose and the token. An agent can never do more than its application holds. One that misbehaves is braked or suspended at the desk, and its next call is refused, with a receipt."],
    diagram: {
      caption: "An agent in its application, its token, REST or MCP, the gateway's four checks, the answer and the receipt; the desk acts on the agent's policy.",
      lanes: [
        ["Agent (inside its application)", "Token endpoint (its own credentials)", "REST or MCP"],
        ["Identity", "The application's grant", "The agent's policy", "Its rate limit"],
        ["The answer", "Receipt: agent · application · partner · purpose · token → the ledger"],
      ],
      base: "The desk: brake and suspend act on the agent's policy",
    },
    diagramSrc: "/explainers/agents.svg",
  },
};

// -- 5. A customer application (/app/[id]) -------------------------------------------------------------------------
export const APPLICATION = {
  simulate: "Simulate requests",
  context: "Application context",
  environment: "Environment",
  products: "Products enabled",
  policy: "Product context and policy",
  singleEvent: "Run Single Event",
  runtime: "Watch Gateway Traffic Live",
  channel: { direct: "Direct", internal: "Internal: the operator's own channel" },
  // the application page's instructions and captions
  productsHint: "Click on each product, view its { } Product document and { } Grant",
  policyCaption: "A grant is this application's entitlement and policy per product.",
  // steps 2 to 4: each a titled heading with its number, like step 1's. An action product (Quality on
  // Demand) has no subscriber document, so its step 4 omits that clause.
  stepTitles: { view: "View Request and Response", behind: "Behind the Scenes" },
  stepText: {
    run: "Click any Product from the list above, select an event to trigger from the drop-down list below, and click Run to see it in action",
    view: "See the inbound request for the triggered event to the gateway, and the gateway's response",
    behind: "See the gateway's response metrics, unified subscriber document used to generate the response, and the runtime receipt for it. Ask the Ledger for any additional details about the triggered event.",
    behindAction: "See the gateway's response metrics and the runtime receipt for it. Ask the Ledger for any additional details about the triggered event.",
  },
  productDocument: "View product document",
  callPanels: {
    request: { title: "Request", caption: "The inbound API call made by the customer application, either directly or through an aggregator." },
    response: { title: "Response", caption: "The outbound data supplied by the Telecom Operator." },
    noRequest: "A subscription has no request: when a source event changes, the operator sends the event to the application's callback.",
  },
  viaPartner: (partner, externalId) => `Via ${partner}${externalId ? ` · granted by ${partner}'s order ${externalId} (TMF931)` : ""}`,
  // Alpenmarkt's page (an application whose products are all actions): a reference architecture
  onMongoDBAction: {
    title: "How does this work on MongoDB?",
    requestPath: [
      "When a Quality on Demand request hits the API gateway, its answer service executes a single query against four colocated ODL datasets: the customer grant (governance rules), the QoS product definition (SLA profile), the unified subscriber-device mapping, and MongoDB Time Series collections tracking streaming cell load. The gateway verifies commercial eligibility and local sector headroom in one pass before triggering the core network policy update—writing an active session document with automated lifecycle expiration and logging an immutable receipt without overloading core stores.",
    ],
    subscriptionPath: [
      "As the core network confirms the policy change or the session reaches expiration, MongoDB Change Streams react to session document updates to drive downstream fulfillment. Using the same governance rules, the stream dispatches real-time status webhooks to the enterprise buyer and emits clean usage records for billing—while appending a verifiable receipt for every state change. Once built for point-of-use boosts, this exact session and telemetry foundation extends incrementally to scheduled capacity reservations.",
    ],
    diagram: {
      caption: "A Quality on Demand request: one query across the grant, the QoS product, the subscriber-device mapping and the cell load, a policy update, an active session and a receipt; then change streams on the session documents drive the buyer's webhooks, the usage records and a receipt per state change. The mapping comes from the AMF and UDM, the cell load from the RAN and NWDAF.",
      lanes: [
        ["QoD API", "Answer service", "One query, four datasets", "Policy update", "Session + receipt"],
        ["Session event", "Change stream", "Same governance", "Webhook + usage", "Receipt"],
      ],
      base: "Source systems: AMF · UDM, RAN · NWDAF",
    },
    diagramSrc: "/explainers/qod-lanes.svg",
  },
  onMongoDB: {
    title: "How does this work on MongoDB?",
    // two paragraphs, the diagram between them: the request path, then the subscription path
    requestPath: [
      "When an external request hits the API gateway, its answer service executes a single query against three colocated ODL documents: the customer grant (governance rules), the product definition (response format), and the unified subscriber profile (answer facts). The gateway ",
      bold("compiles the governed response in one query without touching underlying source systems"),
      ", logging a single immutable receipt document for audit and dispute resolution.",
    ],
    subscriptionPath: [
      "For subscription products, no request arrives from the external customers. Instead, as source systems update, Atlas Stream Processing ingests the updates and writes them into subscriber documents. MongoDB ",
      bold("change streams trigger when subscriber documents are updated"),
      ", emitting an answer using the same mechanics as inbound requests. Since external customer data is colocated with the subscriber documents, the same change stream trigger can identify which external customers have subscribed to alerts for each subscriber, ",
      bold("managing alerting fan-out without any complex rule engine"),
      " or source system queries. The gateway is provided the alert payload and who to send it to, and it delivers the alert to subscribed customers. Any data product built on this foundation can become a ",
      bold("recurring subscription service, unlocking new revenue streams."),
    ],
    diagram: {
      caption: "Two lanes: a request through the answer service, and a source event through the stream processor to a delivery; both end in this page's ledger and the assistant.",
      lanes: [
        ["Request (CAMARA API)", "Answer service", "Grant · legal basis · freshness · quota", "Allow-list projection", "Receipt (append-only)"],
        ["Source event (Kafka)", "Stream processor", "subscriber_facts (merge)", "Change stream → emission", "Delivery + receipt"],
      ],
      base: "This page's ledger, and the assistant (MCP, read-only)",
    },
    diagramSrc: "/explainers/app-lanes.svg",
  },
};

// -- 6. Product Studio: one explainer per sub-page ----------------------------------------------------
// `steps` and the line pages share the keys of the routes they sit on. `/studio/{line}` (the overview) redirects to a
// step, so its explainer has no page to sit on and isn't rendered. The architecture ones carry a diagram (`diagramSrc`).
export const STUDIO = {
  catalog: {
    title: "How a product is made",
    body: ["A product line goes from draft to live in six steps: compose it from the field registry, name its sources, import or generate its contract, set its policy, price it and release it, with a test page to call it on the way. Every change is recorded with who made it, and no customer can call it until it is promoted to sandbox."],
  },
  compose: {
    title: "Starting a product line",
    body: ["Name the product line and its first tier. The product line groups its tiers (standard, premium) in the catalog. Each tier is its own catalog entry, with its own fields and price; the product line is released as one."],
  },
  registry: {
    title: "The field registry",
    body: ["Every field a product can sell is registered once, with its source family and how current that family is kept. Most are held in the fact record, kept by the stream processors; live fields (fiber, QoS, site orders) are read from their source at the call. Composing a product is choosing fields from here, so a product built from registered fields needs no new pipeline."],
    diagram: {
      caption: "Source families feed the fact record's fields, live sources are read at the call; both are registered, and a product's allow-list is chosen from the registry.",
      lanes: [
        ["Source families", "Live sources (fiber, QoS, site orders)"],
        ["The fact record's fields", "Fields read at the call"],
        ["The registry"],
        ["A product's allow-list"],
      ],
    },
    diagramSrc: "/explainers/studio-registry.svg",
  },
  product: {
    title: "Composing the product",
    body: ["Choose the fields this tier returns. They become its allow-list: the only thing that can leave the gateway in an answer, checked on every call."],
  },
  sources: {
    title: "Where the data comes from",
    body: ["The fields chosen decide the sources the product relies on. This step names them and shows how current each is kept against its objective; Validate blocks the release while a source's processor isn't running or is behind."],
    diagram: {
      caption: "The product's fields, their source families, and each family's stream processor and freshness objective.",
      lanes: [
        ["The product's fields"],
        ["Their source families"],
        ["Each family's stream processor", "Its freshness objective"],
      ],
    },
    diagramSrc: "/explainers/studio-sources.svg",
  },
  contract: {
    title: "The contract",
    body: ["A CAMARA product imports its API definition at a pinned version, as the spec defines it or extended with the operator's fields; an operator-defined one has its contract generated from the allow-list. Either way the answer service reads the product's catalog entry at every call: the product is a catalog entry, not a deployment."],
    diagram: {
      caption: "The contract, imported or generated, becomes the product's catalog entry, which the answer service reads at the call.",
      lanes: [
        ["The contract (imported or generated)"],
        ["The product's catalog entry"],
        ["The answer service, reading it at the call"],
      ],
    },
    diagramSrc: "/explainers/studio-contract.svg",
  },
  policy: {
    title: "The policy",
    body: ["The purpose, the legal basis it needs, and what the gateway does when a source falls behind: answer best-effort, answer and mark it, or refuse. A customer's grant can choose to refuse instead."],
  },
  offer: {
    title: "The offer",
    body: ["The price and its unit: per call or per successful answer for a request product (subscriptions are rated per acknowledged delivery, sessions per minute). Rating happens on the receipt, so every charge traces to a governed answer."],
  },
  test: {
    title: "Testing it",
    body: ["Call the product as the operator's own test application, before any customer can. Each test call is governed and receipted like a real one, and never billed."],
  },
  release: {
    title: "Releasing it",
    body: ["Validate, promote to sandbox, record the GSMA certification, promote to certified, then to live: each step is recorded with who did it. A customer can test a certified product in preproduction, with an approved test grant; only a live one can be granted in production."],
  },
  overview: {
    title: "This product line",
    body: ["Where each tier is in its lifecycle, and the product line's next step."],
  },
};
