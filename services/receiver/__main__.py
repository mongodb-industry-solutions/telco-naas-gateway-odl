"""Run the notification receiver in the foreground (a working-session process, like the lag observer).

Usage (from the repo root):
  make receiver                                          # = uv run python -m services.receiver
  uv run python -m services.receiver --port 8500 --environment sandbox

Publishes to nef.monitoring and consent.changes. Needs the Kafka variables in .env (see env.example).
Exit codes: 0 stopped · 2 configuration.
"""

from __future__ import annotations

import argparse
import sys

from sim.envelope import ENVIRONMENTS
from sim.kafka import kafka_config, load_env

PORT = 8500


def main(argv: list[str] | None = None) -> int:
    import uvicorn

    from services.receiver.app import CONSENT_TOPIC, NEF_TOPIC, create_app
    from sim.provisioning import KafkaPublisher

    parser = argparse.ArgumentParser(prog="services.receiver", description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--environment", choices=ENVIRONMENTS, default="sandbox")
    args = parser.parse_args(argv)

    load_env()
    try:
        config = kafka_config()
    except RuntimeError as e:
        print(f"config: {e}", file=sys.stderr)
        return 2
    publishers = {topic: KafkaPublisher(config, topic=topic) for topic in (NEF_TOPIC, CONSENT_TOPIC)}
    for p in publishers.values():
        p.warm_up()  # connect and authenticate before the first callback
    app = create_app(lambda topic, key, value: publishers[topic](key, value), environment=args.environment)
    print(f"receiver on http://127.0.0.1:{args.port} · environment {args.environment} · {NEF_TOPIC}, {CONSENT_TOPIC}",
          flush=True)
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
