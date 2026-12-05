# Every recipe is a single command that delegates to a script, so the same target runs from
# PowerShell, Git Bash and CI. No shell syntax in recipes (loops, redirects, &&, pipes).
.PHONY: install sync frontend setup kafka-smoke seed ingest-deploy ingest-stop lag-observer metering receiver answer agents-env emission sink desk baseline dashboard fulfilment-stub assistant topics topics-recreate

# The first run, in order: `make install` (the Python and front end dependencies), `make setup` (topics, data, credentials, the
# stream processors), then `make dashboard`. See the README.
install: sync frontend

sync:
	uv sync

frontend:
	npm --prefix frontend ci

setup:
	uv run python scripts/setup.py

kafka-smoke:
	uv run python -m sim.tools.kafka_roundtrip

seed:
	uv run python -m sim.seeds load

ingest-deploy:
	uv run python -m ingest.deploy deploy

# Stops the three stream processors: they bill by the hour while they run.
ingest-stop:
	uv run python -m ingest.deploy stop

lag-observer:
	uv run python -m services.lag_observer

# Metering: usage rollups, a rebuildable view of the receipts, every 60 s. `make dashboard` starts it too.
metering:
	uv run python -m services.metering

# The notification receiver: NEF/SCEF and consent callbacks over HTTP into Kafka, on :8500.
receiver:
	uv run python -m services.receiver

# The answer service: CAMARA answers governed at the answer, one receipt each, on :8700.
answer:
	uv run python -m services.answer

# The principals' credentials and the gateway's signing key: secrets to .demo/agents.json, hashes to the database.
# Idempotent; `make setup` and `make dashboard` run it too.
agents-env:
	uv run python scripts/agents.py provision

# The emission service: push products governed and delivered per subscription, one receipt each (no port).
emission:
	uv run python -m services.emission

# The simulated partner sink: every partner's callback host, on :8600; --fail 504 for the retry path.
sink:
	uv run python -m sim.partner_sink

# The desk: the Studio's writes, the only writer of products and product_events, on :8900.
desk:
	uv run python -m services.desk

# Back to the baseline: discard every Studio line that isn't kept, restore the kept lines, reload the seeds.
baseline:
	uv run python -m services.desk.session baseline

# The console: the backend on :8000 and the front end on :3000, with every service behind them. Open http://localhost:3000.
dashboard:
	uv run python scripts/console.py

# The ledger assistant itself: answers the console's "Ask the ledger" from the ledger, on :8950. `make dashboard` starts it too.
assistant:
	uv run python -m services.assistant

# The simulated fulfilment layer: an intent lifecycle over a synthetic inventory, on :8640. The gateway's site orders reach
# it through FULFILMENT_URL.
fulfilment-stub:
	uv run python -m services.fulfilment_stub

# The three Kafka topics: ensure creates what is missing; topics-recreate drops and creates them (stop the processors first).
topics:
	uv run python scripts/topics.py ensure

topics-recreate:
	uv run python scripts/topics.py recreate
