# Telecom Intelligence Monetization - ODL for API Gateways

Learn how MongoDB Atlas turns telco network events into governed pull, push, and action products, with a receipt for every answer and delivery.

A telco holds data that applications would pay to use: whether a SIM was swapped recently, whether a device is roaming, whether a store has capacity for a quality boost. The GSMA Open Gateway initiative describes the slot where operators sell that data through standard CAMARA APIs. The API gateway at that slot authenticates callers and routes requests, and this demo does not replace it. The demo is about the layer the gateway answers from.

That layer is a MongoDB operational data layer (ODL). Events from provisioning, network monitoring and consent systems flow through Kafka and Atlas Stream Processing into one record for each subscriber. The services read that record, together with the product catalog and the buyer's grant, and sell what it knows as pull, push and action products. A web console lets you watch every decision as it is made. This repository is a runnable version of the solution, with simulated telco sources and synthetic data.

| | Today | With the operational data layer | What the business gains |
|---|---|---|---|
| **Answering a request** | Each call reaches back into provisioning, consent and the network core. Latency follows the slowest system, and every call adds load to systems built to run the network. | The answer reads one store that stream processing keeps current. No source system is called on the request path. | Fast, predictable answers as call volume grows, and no new load on the core. |
| **Launching a product** | Each new API is an integration project: new queries across the silos, a new copy of the data, a new deployment. | A product is a document that names the fields it may expose. A new source is one new pipeline into the same record. | New products reach the market sooner, and each one reuses the pipelines the last one paid for. |
| **Proving a decision** | Logs from several systems are pieced together after a dispute or an audit. | Grant, legal basis and quota are checked at the moment of the answer, and the receipt is written with the decision. | Disputes, audits and settlement start from one record of what was shared, with whom and under which rule. |
| **Serving agents** | An AI agent needs hand-written connectors, and nothing limits what it reaches. | An agent finds the products it may call, calls them under its own credential, and leaves the same receipt as any caller. | The operator can sell to agents as it sells to applications, without opening a second, ungoverned path. |

## Where MongoDB shines

- **One operational data layer for every step.** Events, subscriber fact records, the product catalog, grants, quotas, receipts and metering all live in MongoDB, so each decision reads what it needs from a single place.
- **Events become fact records as they arrive.** Atlas Stream Processing projects each provisioning, monitoring and consent event onto the subscriber's record. The record keeps the time the source reported the event, and the lag to the merge is measured. A replayed event changes nothing.
- **A new product is a document.** A product names the fields it may expose and draws them from a field registry. The services read the catalog live, so composing a product at the desk makes it callable within a minute, with no deployment.
- **Receipts are written with the decision.** Grant, legal basis and quota are checked at the moment of the answer, and the receipt records the decision in the same operation. Because receipts are append-only, a correction is a new document and the history stays whole.
- **The ledger can be questioned safely.** An assistant reads the receipts through the MongoDB MCP Server with read-only access. It never sits on the path that answers or delivers, which stays deterministic.
- **The same data serves people and agents.** The console, scripted AI agents over MCP and REST, and partner applications all call the same gateway and leave the same kind of receipt.

## Prerequisites

This solution has the following prerequisites:

- A MongoDB Atlas dedicated cluster (M10 or larger) running MongoDB 9.0, in a project where you can create Stream Processing workspaces
- A database user on that cluster with the Atlas admin role, and your IP address on the project's IP access list
- An Atlas Stream Processing workspace (tier SP10) in the same project, with two connections named `cluster` and `kafka`
- A Kafka cluster that accepts SASL (SASL_SSL with PLAIN, tested on Confluent Cloud), and an API key that can create topics
- Python 3.13 (the project declares 3.12 or later; 3.13 is the version that ran)
- uv 0.12
- Node.js 24 and npm 11
- mongosh 2.8
- GNU Make 4.4
- Git 2.55
- Windows 11, the platform these steps were run on
- Optional, for "Ask the ledger": an Anthropic API key, and a read-only Atlas service account for the hosted MongoDB MCP Server

## Run it locally

1. **Set up Atlas and Kafka.** Create the cluster, the database user, the Stream Processing workspace and its two connections, and have a Kafka cluster and an API key ready. The steps follow in [Set up Atlas](#set-up-atlas) and [Set up Kafka](#set-up-kafka).
2. **Configure.** Copy `env.example` to `.env` and fill in the required names, as [Configure](#configure) describes.
3. **Install.** Run `make install`, as [Install](#install) describes.
4. **Load the data and deploy the pipelines.** Run `make setup`, as [Load the data and deploy the pipelines](#load-the-data-and-deploy-the-pipelines) describes.
5. **Start the console.** Run `make dashboard`, then open http://localhost:3000 ([Run](#run)).
6. **Stop the processors** when you finish, with `make ingest-stop` ([Stop and clean up](#stop-and-clean-up)). They bill by the hour while they run.

In a local run the sources are simulated, and a fulfilment stub stands in for the network's fulfilment layer. `make dashboard` starts the stub with the rest.

## Set up Atlas

Do this in the Atlas UI.

**1. The cluster.** Select your project, then in the left sidebar under **Database** click **Clusters** and **Build a Cluster** (**Create** if the project already has one). Under **Dedicated** choose **M10**, pick a **Cloud Provider & Region** that Stream Processing supports and that is close to your Kafka cluster, type a **Name** (for example `telco-gateway`; it cannot be changed later), and click **Create**. Stream Processing connects only to dedicated clusters, so Flex and Free clusters do not work.

**2. The database user and network access.**
1. Under **Security**, click **Database & Network Access**. On the **Database Users** tab click **Add New Database User**, choose **Password**, enter a username and password, set **Built-in Role** to **Atlas admin**, and click **Add User**. The setup creates pre- and post-images on the fact collection, which needs the `collMod` privilege that a read and write role lacks. A stream processor also needs `atlasAdmin` or `readWriteAnyDatabase`.
2. Under **Network Access**, click **IP Access List** and **Add IP Address**, enter the public IP address of the machine you will run from, and click **Confirm**.

**3. The Stream Processing workspace.** Under **Streaming Data** click **Stream Processing**, then **Create workspace**. Set **Default tier** to `SP10`, type a **Workspace Name** (for example `telco-gateway`), choose the same **Cloud Provider** and **Region** as the cluster, and click **Create**.

**4. The two connections.** In the workspace's panel click **Manage**, open the **Connection Registry** tab and click **+ Add Connection** twice:
1. Choose **Atlas Database**. Set **Connection Name** to `cluster`, **Atlas Cluster** to your cluster, **Execute as** to **Read and write to any database**, and click **+ Add Connection**.
2. Choose **Kafka**. Set **Connection Name** to `kafka`, **Network Access** to **Public IP**, enter your bootstrap server, set **Security Protocol Method** to `SASL_SSL` and **SASL Mechanism** to `PLAIN`, enter the Kafka API key as the **Username** and its secret as the password, and click **+ Add Connection**.

The names `cluster` and `kafka` are the ones the pipelines use. `make setup` stops and names whichever is missing.

**5. Two connection strings.** You need both for the configuration:
- The workspace's: on the **Stream Processing** page click **Connect** in the workspace's panel, choose **Choose a connection method**, open the **Shell** tab and copy the `mongodb://…/` address (without the credentials).
- The cluster's: under **Database** > **Clusters**, click **Connect** on the cluster, choose **Choose a connection method** and copy the `mongodb+srv://…` string. Add the database user and password to it yourself.

## Set up Kafka

You need a Kafka cluster that accepts SASL (SASL_SSL with PLAIN), its bootstrap server, and an API key and secret that can create topics. The pipelines use three topics with fixed names, `provisioning.order-state`, `nef.monitoring` and `consent.changes`; `make setup` creates any that are missing. If your Kafka cluster restricts access by IP address, allow the Atlas Stream Processing addresses.

## Configure

Copy `env.example` to `.env` (it is ignored by Git, so your credentials are never committed) and fill in the required names:

| Name | Required | What to put there |
|---|---|---|
| `MONGODB_URI` | yes | The cluster's `mongodb+srv://…` string, with the database user and password |
| `MONGODB_URI_READONLY` | yes | The same string |
| `MONGODB_DB` | yes | The database name, `gateway` |
| `ASP_WORKSPACE_URI` | yes | The workspace's `mongodb://…/` address, without credentials |
| `KAFKA_BOOTSTRAP` | yes | The Kafka bootstrap server |
| `KAFKA_SASL_USERNAME`, `KAFKA_SASL_PASSWORD` | yes | The Kafka API key and secret |
| `KAFKA_SECURITY_PROTOCOL`, `KAFKA_SASL_MECHANISM` | no | `SASL_SSL` and `PLAIN`, the values for Confluent Cloud |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_BASE_URL` | no | For "Ask the ledger": the API key, and a base URL only if you reach the API through a gateway |
| `ATLAS_MCP_CLIENT_ID`, `ATLAS_MCP_CLIENT_SECRET`, `ATLAS_GROUP_ID`, `ATLAS_CLUSTER_NAME` | no | For "Ask the ledger": a read-only Atlas service account for the MongoDB MCP Server, the project id, and the cluster's name (`gateway-demo` if left empty) |
| The service addresses and `GO_LIVE` | no | Defaults work as they are |

"Ask the ledger" switches on only when all of its names are set. Without them the button says it is not configured and everything else works.

To check the configuration and the two connections without changing anything: `uv run python scripts/setup.py --check`.

## Install

```
make install
```

This runs `uv sync` and `npm --prefix frontend ci`.

## Load the data and deploy the pipelines

```
make setup
```

It runs five steps in order, and each is safe to run again:
1. Checks the workspace has the connections `cluster` and `kafka`.
2. Creates the three Kafka topics.
3. Loads 1,000 synthetic subscribers, with their unique index and pre- and post-images on `subscriber_facts`, and every reference seed: products, grants, buyers, subscriptions, sites, capacity budgets and the field registry.
4. Provisions the agents' credentials and the gateway's signing key. The secrets go to the ignored `.demo/` folder and only their hashes to the database.
5. Deploys and starts the three stream processors.

All data is synthetic. Each service creates its own indexes when it starts.

## Run

```
make dashboard
```

Open http://localhost:3000. The command starts the console and every service it needs, and stops them together when you press Ctrl+C.

## Stop and clean up

The stream processors bill by the hour while they run. When you finish:

```
make ingest-stop
```

## A short tour

1. The first screen is a three-slide introduction. Click **Continue ▸** twice, then **Launch Demo ▸**. It opens the Fraud Prevention App.
2. Open **Run Single Event**, keep **Inbound Standard SIM Swap Request** and click **Run**. The request and the gateway's response appear with the receipt's id. Click **Open the receipt** to read the decision trace.
3. Open **☰ Menu** > **Customers and apps**. Each tile is a customer, its applications and the agents that call for it. Click **Run the fleet (60 s)**, and **Runtime activity** lists every call with its decision, a permit, or a denial with its reason.
4. Open **Ask the ledger**, at the bottom right, and ask which applications were refused most this week, and why. It is optional and needs its own settings: a read-only Atlas service account for the MongoDB MCP Server (client id, secret and project id) and an Anthropic API key. Without them the button says it is not configured and everything else works.
5. Open **☰ Menu** > **Key Takeaways**.

### The products in the tour

Each product below is a document in the `products` collection. It names the fields it may expose, the purpose and legal basis it needs, how fresh its facts must be, and its price. The demo sells five, in three kinds.

A **pull** product answers when an application asks. A **push** product, also called a subscription, sends an event to the application's callback when a fact changes. An **action** product changes the network for a window of time.

| Product | Kind | What it answers, and who calls it in the demo |
|---|---|---|
| SIM Swap (standard) | Pull | Whether the SIM was swapped within a period, in the CAMARA response. Northstar Bank's fraud app calls it before a payment. |
| SIM Swap (premium) | Pull | Adds the date and channel of the last swap, the last device change and the roaming status, each with its as-of time. |
| SIM Swap Subscriptions, standard and premium | Push | An event to the bank's callback when a SIM swap happens, and, in the premium tier, when a device change or roaming change follows. |
| Quality on Demand | Action | A quality boost for a device, for a window of minutes, with the session metered per minute. Alpenmarkt boosts the till in a store. |

The SIM Swap products show the point of the design. They all read the same subscriber record, and the allow-list of each product decides how much of it leaves. The premium tier is not a second integration. It is a wider list of fields from facts the layer already holds.

## High-level architecture

![The technical reference architecture](frontend/public/architecture/technical-reference.svg)

*Events leave the telco's systems through their standard interfaces onto Kafka. Stream processing projects them into subscriber fact records, and deterministic services answer and deliver from those records, writing a receipt each time.*

A second view of the same architecture, [storytelling-view.svg](frontend/public/architecture/storytelling-view.svg), is also in the repository. The parts that matter most follow here.

### How an event becomes an answer

1. **Sources.** Provisioning orders, network monitoring events from the NEF and SCEF, and consent changes leave the telco's systems through their usual interfaces. A receiver replaces phone numbers with a hash at the edge and publishes the events to Kafka.
2. **Stream processing.** One Atlas Stream Processing processor per topic validates each event, checks that the subscriber is known, and projects the event onto the subscriber's fact record. Events that fail a check go to a dead-letter collection with the name of the check.
3. **The fact record.** Each fact keeps the source's own event time as its as-of time, and the pipeline records when it was merged. The same event merged twice changes nothing.
4. **The answer.** The service reads the record, the product and the grant, checks legal basis and quota, returns only the fields on the product's allow-list, and writes the receipt. Push deliveries follow the same checks, triggered by a change stream on the fact records. Action products check what the operator can commit before they ask the network to act.

Today, most of this work happens at request time, and each call pays for it. Here it happens once, as the event arrives, so a request is a read and a decision. The operator can then promise a freshness objective for each product, and state the age of every answer, because the layer measures the lag from the source's own clock.

### The rules that always hold

- **No model on the request or emission path.** Deterministic code decides every answer and delivery. Agents appear only as callers, as a read-only assistant over the receipts, or at design time.
- **Receipts are append-only.** A receipt is written once, in the same operation as the decision it records. A correction is a new document.
- **A product's allow-list is the only thing that leaves.** No field outside it, no derived value, and no personal data. The fact record holds hashes and never a phone number.
- **Source time is kept.** Nothing fabricates a timestamp, and the lag between the source and the merge is recorded.

### Three documents, one read, one receipt

Three kinds of document do most of the work, and they sit side by side in one database: the subscriber's fact record, the product, and the application's grant. Because they live together, the question every answer asks, "may this application have these fields about this subscriber now?", is one read and not a join across systems.

**The subscriber's record** holds what is known about one subscriber, grouped in families, each with its own as-of time. This is `subscriber_facts`, trimmed:

```json
{
  "_id": "sub-000001",
  "identifiers": { "msisdn_hash": "9f2c…", "current_iccid_hash": "41ab…" },
  "sim_changes": [
    { "ts": "2026-11-26T09:14:02Z", "channel": "retail", "via": "provisioning", "event_id": "evt-0192" }
  ],
  "device_changes": [ { "ts": "2026-11-26T09:15:40Z", "association_type": "imeiChange", "event_id": "evt-0193" } ],
  "roaming": { "roaming": false, "as_of": "2026-11-26T08:02:11Z", "via": "nef-monitoring" },
  "legal_basis": {
    "dpv:FraudPreventionAndDetection": { "basis": "legitimate_interest", "status": "granted", "version": "lb-1" }
  },
  "as_of": { "sim_changes": "2026-11-26T09:14:02Z", "roaming": "2026-11-26T08:02:11Z" },
  "merge_time": "2026-11-26T09:14:02.310Z"
}
```

**The product** states what may leave and under which rules. This is `sim-swap-premium`, trimmed:

```json
{
  "product_id": "sim-swap-premium",
  "kind": "request",
  "camara_api": "sim-swap",
  "fields": ["sim_changes.ts", "sim_changes.channel", "as_of.sim_changes",
             "device_changes.ts", "roaming.roaming", "as_of.roaming"],
  "purpose": "dpv:FraudPreventionAndDetection",
  "legal_basis_required": "legitimate_interest",
  "freshness": { "objective_watermark_age_ms": 2000, "behaviour": "answer_marked" },
  "price": { "amount": 0.03, "currency": "GBP", "unit": "per_successful_answer" },
  "source_dependencies": ["prov-orders", "nef-monitoring", "consent-platform"]
}
```

**The grant** records that one application may buy one product, in one environment, within a quota:

```json
{
  "grant_id": "g-northstar-ss-prm-prod",
  "application_id": "app-northstar-fraud",
  "product_id": "sim-swap-premium",
  "environment": "production",
  "purpose": "dpv:FraudPreventionAndDetection",
  "status": "active",
  "valid_from": "2026-10-01T00:00:00Z",
  "quota": { "limit": 10000000, "window": "day" },
  "rating_profile": "per-successful-answer"
}
```

**The hero query** reads all three, and the field registry and feed definitions the product points to, in one round trip. One aggregation starts at the product and looks up the rest. `P` is the product, `A` the application, `E` the environment and `H` the hash of the subscriber's number.

```js
db.products.aggregate([
  { $match: { product_id: P } },
  { $lookup: { from: "field_registry", localField: "fields",
               foreignField: "field_id", as: "registry" } },
  { $lookup: { from: "source_dependencies", localField: "source_dependencies",
               foreignField: "dependency_id", as: "feeds" } },
  { $lookup: { from: "grants", localField: "product_id", foreignField: "product_id",
               pipeline: [
                 { $match: { application_id: A, environment: E, status: "active" } },
                 { $limit: 1 } ],
               as: "grant" } },
  { $lookup: { from: "subscriber_facts",
               pipeline: [
                 { $match: { "identifiers.msisdn_hash": H } },
                 { $limit: 1 } ],
               as: "record" } }
])
```

Run against this demo's data, it returns the product with its six fields and three feeds, the grant, and the subscriber's record, in about three milliseconds on the server. For an application with no grant, or a number the layer does not hold, the `grant` or `record` array comes back empty, and the service refuses with that reason. The answer service in this repository makes the same reads as a short run of indexed lookups. The aggregation is the same read as one operation, which is only possible because the three documents live in one database.

With the read in hand, the service decides, and then it writes. It takes one quota counter with an atomic conditional increment, and it writes one receipt. The receipt is a single document that holds the whole decision, trimmed:

```json
{
  "receipt_id": "rcpt-…",
  "kind": "invocation",
  "ts": "2026-11-26T09:20:00Z",
  "application_id": "app-northstar-fraud",
  "product_id": "sim-swap-premium",
  "grant_id": "g-northstar-ss-prm-prod",
  "interface": "rest",
  "legal_basis": "legitimate_interest",
  "authorization": { "decision": "PERMIT", "reasons": [] },
  "readiness": { "state": "FRESH", "watermark_age_ms": 310, "objective_ms": 2000,
                 "as_of": { "sim_changes": "2026-11-26T09:14:02Z" } },
  "result": { "state": "EXECUTED", "answer_snapshot": { "swapped": true, "channel": "retail" } },
  "transport": { "state": "RESPONDED", "http_status": 200 },
  "rating": { "state": "RATED", "unit": "per_successful_answer", "amount": 0.03, "currency": "GBP" },
  "subscriber_ref": "9f2c…"
}
```

Today, answering a call, checking a grant and recording the decision are three jobs in three systems, so the evidence of what was shared is assembled afterwards and can disagree with what happened. Here the answer and its proof are written together, in the same database that holds the data. The business gets a ledger it can settle against, audit and defend, and a developer building the next product writes no new plumbing for any of it.

### Ready for agents

An AI agent calls a gateway differently from an application. It does not read documentation in advance. It asks what it can do, picks a tool, and calls it. The data layer makes the gateway ready for that without a second path.

- **The catalog is the tool list.** The gateway's MCP endpoint lists one tool for each operation of every pull product the caller may use now, and the tools of the request-time and action products it may use (Quality on Demand, for one). A product promoted in the catalog appears in the agent's next list, with no change to the agent or the service.
- **The allow-list bounds what an agent can learn.** An agent gets the fields a product lists, under the grant its principal holds, and nothing it can assemble from outside that list.
- **Every call is the same call.** A tool call runs the same checks as a REST call: grant, legal basis, purpose, quota and rate limit. A suspended agent lists nothing and can call nothing.
- **Every call is attributed.** The receipt names the agent, the door it came through (`rest` or `mcp`), the tool and a trace identifier, so an operator can see what each agent did and why it was allowed.
- **Agents read the ledger, not the path.** The ledger assistant answers questions about receipts through the MongoDB MCP Server, with read-only access. The hot path stays deterministic.

Without such a layer, an agent is either blocked, because nothing is safe to expose, or connected through hand-built integrations that bypass the governance an application would face. With it, the operator can sell the same products to agents as to applications, price them the same way, and show the same receipt for either.

### What else the same architecture can sell

A new product on this architecture takes one of two forms. When the fact record already holds the data, the product is a catalog entry, and no code changes. When the data is new, the work is one new pipeline from the source system into the record, on the same pattern as the three that exist. The services, the grant check, the receipt and the agent tool list all carry over.

**Products the record can already serve, or nearly.** The fact record already holds roaming, call forwarding, reachability and device changes. They need little more than a product definition, and they map to CAMARA's Device Roaming Status, Device Reachability Status, Call Forwarding Signal and Device Swap APIs.

**Products on the CAMARA roadmap.** The table lists CAMARA APIs that are stable, or that working groups have put forward for recent meta-releases, and what each would need from the layer.

| Product | What it sells | What the architecture adds |
|---|---|---|
| Number Verification | Confirms that the user of an application owns the number, replacing one-time passwords. | A request-time call to the network function, never stored. The product, grant and receipt are as they are today. |
| Location Verification | Whether a device is in an area, for fraud and delivery checks. | A pipeline from the network's location events into a location family on the record. Consent is already part of the record. |
| Reserved quality on demand | Capacity booked for a future window and area, such as a broadcaster at a venue. CAMARA's Network Slice Booking is working toward its first release. | A reservation document with a window and a state beside the existing `sessions`, and a check against the capacity the operator can commit at booking time. |
| Network and session insights | How a connection performs, so an application can adapt before users feel it. CAMARA has Network Insights and Session Insights in progress. | Radio and session KPIs streamed into a MongoDB time series collection and read in the eligibility check. |
| IoT SIM fraud prevention | Whether a SIM of a connected device has been moved to another device or behaves unusually. CAMARA has this API in progress. | A device-association family on the record, fed by the same provisioning pipeline that feeds SIM swap. |
| Scam signal | A signal that a call or number is linked to scam activity. GSMA Open Gateway offers it on demand. | A pipeline from the operator's fraud systems. Because the answer is a risk signal, the allow-list and legal basis matter most here. |

**Products outside CAMARA.** The layer does not depend on CAMARA. Any data an operator can attach to a subscriber or a site can become a product, and a new buyer needs only a grant.

- **Teleoperated and autonomous driving.** Remote driving needs a guaranteed uplink for the length of a drive. The [GSMA's 2026 convergence report on automotive](https://www.gsma.com/solutions-and-impact/gsma-open-gateway/wp-content/uploads/2026/06/Convergence-Report-Automotive.pdf) and a [teledriving statement of requirements](https://www.gsma.com/solutions-and-impact/gsma-open-gateway/wp-content/uploads/2026/09/SOR-Elmo-QoD-for-Teledriving.pdf) ask operators for a quality-on-demand session per drive, with continuity or a clear report when quality cannot be held. The session document and the receipt of what was promised and what was measured are the ones the demo already uses for a till. The new work is a pipeline of vehicle connectivity and coverage events into the record.
- **Live events and broadcasting.** A venue, a booked window and cameras that join as crews arrive. It is the reserved quality product above, sold to a broadcaster.
- **Logistics and manufacturing.** A site-level connectivity guarantee for a warehouse or a plant, priced per site and window. The demo's quality boost for a till, held for a window, is the same shape.
- **Insurance and mobility.** A pushed event when a connected vehicle or device changes state, sold as a subscription. Consent and legal basis decide what each insurer may receive.

Each of these has the same business shape as the products in the tour. The operator sells data it already holds, to a buyer that cannot get it elsewhere, under a grant it can prove. What changes between products is the pipeline that feeds the record and the definition that names the fields.

## Tech stack

| Layer | Technology |
|---|---|
| Data layer | MongoDB Atlas (dedicated cluster), Atlas Stream Processing |
| Messaging | Kafka (SASL), through `confluent-kafka` 2.16 |
| Services | Python, FastAPI 0.143, PyMongo 4.18, Uvicorn 0.54 |
| Assistant | Anthropic SDK 2.3 and the MongoDB MCP Server (`mcp` 2.3) |
| Console | Next.js 16, React 19, the `@via-ds` components |
| Tooling | uv, npm, GNU Make, mongosh |

## Repository layout

| Folder | What is in it |
|---|---|
| `backend/` | The console's FastAPI entry point. |
| `frontend/` | The Next.js console, and the architecture figures in `frontend/public/architecture/`. |
| `services/` | The answer, emission, receiver, desk, metering, assistant and lag observer services, the console's data routes, and the stand-in for the fulfilment layer. |
| `sim/` | Simulated telco sources, the agent fleet and the partner sink. |
| `ingest/` | The three stream processors' pipelines and the script that deploys them. |
| `schemas/`, `contracts/`, `seed/` | The JSON Schemas, the imported CAMARA, TMF and 3GPP specifications, and the synthetic seed data. |
| `scripts/` | The tools the run uses: the console launcher, the setup, the topics and the agents' credentials. |

## Common errors

| What you see | Why, and what to do |
|---|---|
| `these names are empty in .env: …` | Fill in the names it lists (see `env.example`) and run `make setup` again. |
| `not authorized on gateway to execute command { collMod: … }` | The database user lacks the privilege to create pre- and post-images. Give it the **Atlas admin** role (Atlas: **Database & Network Access**, **Database Users**, **Edit**), wait a minute, and run `make setup` again. |
| Every call returns HTTP 503 `UNAVAILABLE`, the receipt cannot be found, or the status shows `authentication failed` | The console is reading a different database or workspace from the one you set up. A variable that is already set in your shell, such as `MONGODB_URI_READONLY`, takes precedence over `.env`. Remove it from the shell and start `make dashboard` again. |
| `make setup` stops at the connections | The workspace has no connection with the exact name `cluster` or `kafka`. Add it in the **Connection Registry**. |

## License

MIT. See [LICENSE](LICENSE).

## Contact

Aditya Vikram Roy, aditya.roy@mongodb.com
