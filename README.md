# EventOps AI

**Event-driven operations platform — backend reliability foundation.**

EventOps AI is being developed as a multi-tenant event operations SaaS. The current repository implements the backend ingestion and processing foundation; the organization model, tenant isolation, web dashboard, and AI copilot are **planned, not yet implemented**.

> **Status:** EOP-005 reliability work is merged in [PR #1](https://github.com/somulavarikalyan-svg/event-driven-data-platform/pull/1). Deployment safety guidance is documented below. This is a development environment, **not a production-ready multi-tenant service**.

## What works today

- **HTTP ingestion:** FastAPI `POST /emit` validates an event and publishes it to Kafka, assigning an `event_id`, timestamp, and request ID.
- **Event persistence:** A Kafka worker inserts events into PostgreSQL's `events_raw` table. A unique `event_id` constraint prevents duplicate rows when messages are reprocessed.
- **Failure recovery:** Failed database writes are published to `transactions.retry`, with retry metadata and exponential backoff. A separate retry consumer retries processing and sends exhausted events to `transactions.dlq`.
- **Poison-message quarantine:** Invalid JSON, unexpected event shapes, and invalid event fields are routed to the DLQ with a reason code and bounded original-payload representation (at most 4 KiB before base64 encoding).
- **Kafka offset safety:** Retry/DLQ/quarantine publication waits for producer completion before the source consumer commits its offset.
- **Local operations:** Docker Compose includes Kafka, ZooKeeper, PostgreSQL, API/worker services, Kafka UI, Redis, Prometheus, and Grafana.
- **Tests and CI:** pytest tests cover API behavior, idempotency, retry/DLQ processing, publish acknowledgements, quarantine, and credential handling. GitHub Actions runs tests and builds API/worker images.

### Event flow

```text
POST /emit
    |
    v
FastAPI --> Kafka: events --> primary worker --> PostgreSQL: events_raw
                                  |
                      invalid event / DB failure
                                  |
                  +---------------+---------------+
                  |                               |
             invalid input                  write failure
                  |                               |
                  v                               v
         transactions.dlq                 transactions.retry
                                                  |
                                                  v
                                           retry consumer
                                             /       \
                                           success   retry limit exceeded
                                             |               |
                                             v               v
                                         PostgreSQL    transactions.dlq
```

Processing is designed for **at-least-once delivery with idempotent database inserts**, not exactly-once end-to-end delivery. The local Kafka configuration uses a single broker and is not highly available.

## Technology

| Layer | Current implementation |
| --- | --- |
| HTTP API | Python 3.12, FastAPI, Pydantic |
| Event streaming | Apache Kafka (Confluent Platform 7.5), ZooKeeper |
| Consumers | Python, kafka-python |
| Persistence | PostgreSQL 15, psycopg, JSONB |
| Container environment | Docker Compose |
| Logging | structlog |
| Local tooling | Kafka UI, Redis/RedisInsight, Prometheus, Grafana |
| Testing and CI | pytest, GitHub Actions |

## Quick start — **new local installations only**

**Prerequisites:** Docker Desktop with Compose, and a terminal. The steps below initialize a fresh development stack. If you already have Kafka/ZooKeeper data, **read the upgrade warning in the next section before recreating any services**.

1. Copy the environment template and replace placeholder passwords and API key:

   ```bash
   cp .env.example .env
   ```

   Set `API_KEY` to a long random value in `.env`; the example value is not a secure credential.

2. Provision the externally managed ZooKeeper volumes using the exact names in
   `.env` (the defaults below are safe for this new local project):

   ```bash
   docker volume create event-driven-data-platform_zookeeper_data
   docker volume create event-driven-data-platform_zookeeper_log
   ```

   If you changed `ZOOKEEPER_DATA_VOLUME` or `ZOOKEEPER_LOG_VOLUME`, create
   those exact volume names instead.

3. Build and start the core services:

   ```bash
   docker compose up -d --build postgres zookeeper kafka db-init api worker retry_consumer
   docker compose ps
   ```

4. Ensure the Kafka topics exist (the local broker also has auto-creation enabled):

   ```bash
   docker compose exec -T kafka kafka-topics --bootstrap-server kafka:29092 --create --if-not-exists --topic events --partitions 1 --replication-factor 1
   docker compose exec -T kafka kafka-topics --bootstrap-server kafka:29092 --create --if-not-exists --topic transactions.retry --partitions 1 --replication-factor 1
   docker compose exec -T kafka kafka-topics --bootstrap-server kafka:29092 --create --if-not-exists --topic transactions.dlq --partitions 1 --replication-factor 1
   ```

5. Submit a test event. Replace `YOUR_API_KEY` with the value configured in `.env`:

   ```bash
   curl -i -X POST http://localhost:8000/emit \
     -H "Content-Type: application/json" \
     -H "X-API-Key: YOUR_API_KEY" \
     -d '{"event_type":"order.created","payload":{"order_id":"demo-001"}}'
   ```

   A successful request returns `status: "ok"` and an `event_id`. API health: http://localhost:8000/health.

6. Verify the persisted event (if you changed `POSTGRES_USER` or `POSTGRES_DB` in `.env`, substitute those values):

   ```bash
   docker compose exec -T postgres psql -U postgres -d mydb -c "SELECT event_id, event_type, created_at FROM events_raw ORDER BY id DESC LIMIT 5;"
   ```

   Inspect the processing logs with `docker compose logs --tail=100 worker retry_consumer`.

Optional tools can be started individually:

```bash
docker compose up -d kafka-ui
# Additional local tools, if needed:
docker compose up -d redis redisinsight prometheus grafana
```

| Local interface | URL |
| --- | --- |
| FastAPI health | http://localhost:8000/health |
| FastAPI interactive docs | http://localhost:8000/docs |
| Kafka UI (optional) | http://localhost:8080 |
| RedisInsight (optional) | http://localhost:8001 |
| Prometheus (optional) | http://localhost:9090 |
| Grafana (optional) | http://localhost:3000 |

The optional tooling is intended for local development; do not expose these ports or the PLAINTEXT Kafka listener to untrusted networks.

## Important: ZooKeeper/Kafka upgrade safety

**Existing initialized stacks must not be upgraded blindly.**

The EOP-005 Compose changes add named volumes for both `/var/lib/zookeeper/data` and `/var/lib/zookeeper/log` while keeping Kafka's `kafka_data` volume. Changing the storage source **does not automatically migrate existing ZooKeeper metadata**. Retaining the previous Kafka log metadata while initializing a new ZooKeeper state can prevent the broker from starting with `InconsistentClusterIdException`.

ZooKeeper volumes are externally managed and explicitly named. Compose now
fails if either configured volume is missing; it does not migrate or validate
the metadata inside a volume. External volumes are a missing-volume guard, not
a cluster-identity guarantee.

Before deploying to an existing stack:

- Inventory the **existing** ZooKeeper container mounts and source volume contents; identify both data and transaction-log sources.
- Discover the named volume values using `docker compose config` and inspect them with `docker volume inspect`; do not assume project defaults.
- Back up Kafka and both ZooKeeper directories consistently during a controlled maintenance window.
- Rehearse the restore on disposable copies. Verify the ZooKeeper `/cluster/id` equals the Kafka `meta.properties` `cluster.id` before starting Kafka.
- Verify broker health, topics, consumer groups/offsets, lag, and synthetic event processing after recovery.
- Upgrades from legacy anonymous ZooKeeper volumes are unsupported unless the exact old data and transaction-log volumes are identified, copied, and pass the disposable-clone checks in the [ZooKeeper volume migration runbook](./ZOOKEEPER-VOLUME-MIGRATION.md).
- **Never** use `docker compose down -v`, delete `kafka_data`, or remove `meta.properties` as a troubleshooting shortcut.

Fresh-install volume provisioning is documented above. If no matching ZooKeeper state or consistent backup exists, do not deploy the Compose change to that initialized installation.

## Run tests

For Python 3.12 on the host:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -q
```

Or run the full suite with the Docker test runner:

```bash
docker compose run --build --rm test-runner
```

Local validation for EOP-005 reported **53 passing tests** in both environments; GitHub Actions also passed for the feature branch. These are point-in-time results, not a guarantee for future changes.

## Configuration

The root `.env.example` includes database credentials, the optional `API_KEY`, API rate limiting, and Grafana credentials. Most Docker service connection values are defined in `docker-compose.yml`.

| Setting | Purpose |
| --- | --- |
| `API_KEY` | Optional shared key for `POST /emit` via `X-API-Key`; **not tenant authentication** |
| `RATE_LIMIT_WINDOW_SECONDS`, `RATE_LIMIT_MAX_REQUESTS` | In-process, client-IP-based API throttling |
| `POSTGRES_*` | PostgreSQL connection settings |
| `KAFKA_BOOTSTRAP`, `KAFKA_TOPIC`, `KAFKA_GROUP` | Broker, input topic, and consumer group |
| `KAFKA_RETRY_TOPIC`, `KAFKA_DLQ_TOPIC` | Retry and dead-letter topics |
| `RETRY_LIMIT`, `RETRY_DELAY_BASE_SECONDS` | Retry count and exponential-backoff base |

The API key is optional in the current development implementation; if unset, `/emit` is not protected by that key. Rate limiting is in-memory and does not provide distributed enforcement.

## Repository guide

```text
services/
  api/main.py                 # FastAPI ingestion
  worker/common.py            # Kafka/PostgreSQL factories, event validation, quarantine
  worker/worker.py             # Primary consumer
  worker/retry_consumer.py    # Retry consumer and DLQ routing
  tests/Dockerfile            # Container-based pytest runner
database/schema.sql           # events_raw table and unique event_id index
tests/                        # API, worker, retry/DLQ, quarantine and ack tests
docker-compose.yml            # Local service orchestration
.env.example                  # Development configuration template
.github/workflows/ci.yml      # CI tests and image builds
QUICK-START.md                # Additional local infrastructure notes
```

## Roadmap

| Milestone | Scope | State |
| --- | --- | --- |
| EOP-001–004 | End-to-end processing, idempotency, retry/DLQ, recovery validation | Implemented in development |
| EOP-005 | Poison-message quarantine, acknowledgement safety, reliability tests | Merged in PR #1; legacy-volume upgrade requires verified migration |
| EOP-006 | Organizations, authentication, roles, tenant isolation | Planned |
| EOP-007 | Tenant-scoped ingestion and event/failure APIs | Planned |
| Later | Next.js operations dashboard, controlled replay, audit trail, alerts and AI copilot | Planned |

**Do not treat the future SaaS features as shipped functionality.** See [PR #1](https://github.com/somulavarikalyan-svg/event-driven-data-platform/pull/1) for the merged reliability work.

## Project maturity

This repository is currently a **development and learning implementation** of a resilient event-processing backend. Multi-tenancy, tenant-aware authorization, production secret management, deployment hardening, disaster-recovery procedures, and operational controls are incomplete. Avoid processing sensitive or production customer data until those controls are implemented and verified.
