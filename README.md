# Telecom Intelligence Monetization - ODL for API Gateways

Learn how MongoDB Atlas turns telco network events into governed pull, push, and action products, with a receipt for every answer and delivery.

This repository is a runnable version of the solution: simulated telco sources feed a stream pipeline on MongoDB Atlas, services answer and deliver governed products, and a web console lets you watch every decision as it is made.

## Where MongoDB shines

- **One operational data layer for every step.** Events, product-scoped fact records, the product catalog, grants, quotas, receipts and metering all live in MongoDB, so a decision reads what it needs in one place.
- **Events become product-scoped fact records.** Atlas Stream Processing reads provisioning events, network monitoring events and consent changes from Kafka and projects each one onto a subscriber's fact record in `subscriber_facts`. Each fact keeps the time the source reported it (its as-of time), and the pipeline records the lag between that time and the moment it was merged. The same event merged twice changes nothing.
- **A product is a document, not a deployment.** A product lists the fields it may expose (its allow-list) and is composed from a field registry. The services read the `products` collection live, so a new product is a catalog entry.
- **Every answer and delivery leaves a receipt.** Each decision is governed at that moment (grant, legal basis, quota), projected through the product's allow-list, and written as an append-only receipt that records the decision trace. Corrections are new documents.
- **The ledger can be questioned safely.** "Ask the ledger" gives an assistant read-only access to the receipts through the MongoDB MCP Server. It is never on the request or emission path: answers and deliveries are decided by deterministic code.
- **Open to your deployment.** The data layer is MongoDB, and the repository runs against an Atlas cluster you create.

## High-level architecture

![Figure 1: the technical reference architecture](frontend/public/architecture/technical-reference.svg)

*Figure 1. Events leave the telco's systems through their standard interfaces onto Kafka. Stream Processing projects them into product-scoped fact records. The answer and emission services govern each answer and delivery, and write a receipt.*

A second view of the same architecture, [storytelling-view.svg](frontend/public/architecture/storytelling-view.svg), is also in the repository.

## Tech stack

| Layer | Technology |
|---|---|
| Data layer | MongoDB Atlas (dedicated cluster), Atlas Stream Processing |
| Messaging | Kafka (SASL), through `confluent-kafka` 2.16 |
| Services | Python, FastAPI 0.143, PyMongo 4.18, Uvicorn 0.54 |
| Assistant | Anthropic SDK 2.3 and the MongoDB MCP Server (`mcp` 2.3) |
| Console | Next.js 16, React 19, the `@via-ds` components |
| Tooling | uv, npm, GNU Make, mongosh |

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

## Walk through the demo

1. The first screen is a three-slide introduction. Click **Continue ▸** twice, then **Launch Demo ▸**. It opens the Fraud Prevention App.
2. **Run single event.** In the app, open **Run Single Event**, keep **Inbound Standard SIM Swap Request** and click **Run**. The request and the gateway's response appear, with the receipt's id. Click **Open the receipt** or **Runtime Receipt** to read the decision trace.
3. Open **☰ Menu** > **Customers and apps**. Each tile is a customer, its applications and the agents that call for it. Click **Run the fleet (60 s)**: the agents call the gateway, and **Runtime activity** lists every call with its decision, a permit, or a denial with its reason.
4. **Ask the ledger** (bottom right) opens the assistant. With the optional names configured, ask for example which applications were refused most this week, and why. Without them it says it is not configured.
5. Open **☰ Menu** > **Key Takeaways**.

## Stop and clean up

The stream processors bill by the hour while they run. When you finish:

```
make ingest-stop
```

## Local run

In a local run the fulfilment stub stands in for the network's fulfilment layer, and the sources are simulated. `make dashboard` starts the stub with the rest.

## Common errors

| What you see | Why, and what to do |
|---|---|
| `these names are empty in .env: …` | Fill in the names it lists (see `env.example`) and run `make setup` again. |
| `not authorized on gateway to execute command { collMod: … }` | The database user lacks the privilege to create pre- and post-images. Give it the **Atlas admin** role (Atlas: **Database & Network Access**, **Database Users**, **Edit**), wait a minute, and run `make setup` again. |
| Every call returns HTTP 503 `UNAVAILABLE`, the receipt cannot be found, or the status shows `authentication failed` | The console is reading a different database or workspace from the one you set up. A variable that is already set in your shell, such as `MONGODB_URI_READONLY`, takes precedence over `.env`. Remove it from the shell and start `make dashboard` again. |
| `make setup` stops at the connections | The workspace has no connection with the exact name `cluster` or `kafka`. Add it in the **Connection Registry**. |

## License

MIT. See [LICENSE](LICENSE).
