// Landing step 1, "Data Product Opportunity": the telco's silos, the API gateway and the
// products it serves, in three states. The boxes are illustrative of a real telco's estate; the products tagged NEXT-GEN
// are not in the demo catalog and the narrative says so. Wires are told from the telco's side:
//   today (opportunity, nextgen): the gateway queries each silo at request time, so every line is a request and an answer
//   (both ends), and so is each line to a product;
//   unified: the silos feed the data platform by change data capture, one way (the platform writes nothing back); the
//   gateway reads the platform and answers its products, so those lines run both ways.

export const SOURCE_GROUPS = [
  { id: "bss", title: "BSS & Customer Layer", nodes: [
    { id: "crm", name: "CRM & Subscriber Mgmt", tech: "Relational DB · SQL / JSON", tone: "blue" },
    { id: "ocs", name: "Billing & Charging (OCS)", tech: "In-Memory / Relational · Diameter / CDRs", tone: "red" },
    { id: "provisioning", name: "Provisioning / Order Mgmt", tech: "Relational DB · SOAP / XML / JSON", tone: "red" },
  ] },
  { id: "oss", title: "OSS & Service Layer", nodes: [
    { id: "inventory", name: "Service Inventory & Catalog", tech: "Graph / Document / SQL · JSON / XML", tone: "purple" },
    { id: "fault", name: "Fault & Performance (FM/PM)", tech: "Time-Series / Relational · SNMP / CSV", tone: "purple" },
  ] },
  { id: "core", title: "Core Network & Control", nodes: [
    { id: "udm", name: "Subscriber Stores (UDM/HSS)", tech: "In-Memory / KV Store · 3GPP SBI / Diameter", tone: "pink" },
    { id: "fivegc", name: "5GC / EPC (AMF, SMF, PCF)", tech: "Control-Plane State · HTTP/2 JSON / SBI", tone: "pink" },
    { id: "exposure", name: "Exposure Layer (NEF/SCEF)", tech: "Stateless Exposure · REST / JSON", tone: "pink" },
  ] },
  { id: "ran", title: "Transport, Edge & RAN", nodes: [
    { id: "mec", name: "MEC & DPI Packet Brokers", tech: "Streaming / Columnar · NetFlow / IPFIX", tone: "teal" },
    { id: "ran", name: "gNodeB / eNodeB & RIC", tech: "Time-Series / Binary · Radio KPIs / E2", tone: "teal" },
  ] },
];

export const PRODUCTS_HEADING = "Consumer & CAMARA Data Products";

export const PRODUCTS = [
  { id: "sim", color: "red", tag: "LIVE TODAY", name: "SIM Swap & Fraud API",
    does: "Detects recent SIM changes to block account takeover.", stitches: "Provisioning + UDM/HSS + OCS Billing",
    industries: "Banking, Fintech, Crypto & Digital Wallets" },
  { id: "location", color: "blue", tag: "LIVE TODAY", name: "Device Location & Geofencing API",
    does: "Verifies real-time device proximity for compliance & safety.", stitches: "5GC AMF + gNodeB/RIC + CRM Consent",
    industries: "Financial Fraud, Logistics, Insurance & Emergency" },
  { id: "qod", color: "orange", tag: "NEXT-GEN API", nextgen: true, name: "Quality on Demand / Slicing API",
    does: "Low latency & bandwidth on demand.", stitches: "5GC PCF/SMF + gNodeB/RIC + Inventory SLA",
    industries: "Cloud Gaming, Live Broadcast, Drones & Telehealth" },
  { id: "qos", color: "green", tag: "NEXT-GEN API", nextgen: true, name: "Network Congestion & Predictive QoS",
    does: "Forecasts cell throughput & congestion along routes.", stitches: "gNodeB/RIC + Fault/Perf (FM/PM) + Inventory",
    industries: "Autonomous Vehicles, Fleet Logistics & Connected Rail" },
  { id: "kyc", color: "purple", tag: "NEXT-GEN API", nextgen: true, name: "Consented KYC & Customer Insights",
    does: "Delivers zero-PII identity & trust context for agents.", stitches: "OCS Billing + MEC/DPI + CRM Consent",
    industries: "Agentic AI Platforms, Banking, E-Commerce & Travel" },
];
export const SERVED_VIA = "Served via: Unified Operational Data Layer";

export const GATEWAY = { name: "API Gateway & Mediation", note: "(Synchronous Orchestration & Stitching)" };

export const PLATFORM = {
  title: "Unified Telco Data Platform",
  tag: "MongoDB Operational Data Layer",
  capabilities: ["Operational Data Store", "CDC & Event Streaming", "Canonical JSON (SID)", "Unified Consent"],
};

// source node -> product it feeds (today); the colour is the product's
export const SOURCE_LINKS = [
  ["crm", "location"], ["ocs", "sim"], ["provisioning", "sim"], ["udm", "sim"], ["fivegc", "location"], ["ran", "location"],
];
export const NEXTGEN_SOURCE_LINKS = [
  ["fivegc", "qod"], ["ran", "qod"], ["inventory", "qod"],
  ["ran", "qos"], ["fault", "qos"], ["inventory", "qos"],
  ["ocs", "kyc"], ["mec", "kyc"], ["crm", "kyc"],
];
export const UNIFIED_SOURCES = SOURCE_GROUPS.flatMap((g) => g.nodes.map((n) => n.id));

export const WIRE_COLORS = { red: "#e43e43", blue: "#1686dc", orange: "#ed9700", green: "#248d37", purple: "#9129ba", teal: "#009d91" };
// the unified state's silo-to-platform lines are one colour: the platform is the one thing they feed
export const FEED_COLOR = "blue";
