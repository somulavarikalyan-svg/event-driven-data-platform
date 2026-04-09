# Event pipeline: FastAPI → Kafka → Worker → Postgres

Minimal E2E pipeline (microservices): **API** and **Worker** can run on the host or in Docker.

**Definition of done:** FastAPI `POST /emit` → Kafka topic `events` → Worker consumes → inserts into `events_raw` → verify rows in Postgres.

---

## Option A: Run with Docker (API + Worker in containers)

From project root:

```bash
# 0) Configure env vars (recommended)
cp .env.example .env

# 1) Build and start the full stack (Postgres, Kafka, API, Worker, + db-init)
docker compose up -d --build

# 2) Create Kafka topic "events" (one-time)
docker exec kafka kafka-topics --create --topic events --bootstrap-server localhost:9092 --partitions 1 --replication-factor 1

# 3) Test: emit an event
curl -s -X POST http://localhost:8000/emit \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_KEY" \
  -d '{"event_type": "user_signup", "payload": {"user_id": "123", "email": "a@b.com"}}'

# 4) Verify row in Postgres
docker exec -it postgres psql -U postgres -d mydb -c "SELECT * FROM events_raw ORDER BY id DESC LIMIT 5;"
```

- **API:** http://localhost:8000 (health: http://localhost:8000/health)  
- **Worker:** runs in background; no port.  
- **db-init** applies `database/schema.sql` once so `events_raw` exists before the worker starts.

## Kafka retry/DLQ pipeline

The worker now publishes failed insert attempts to `transactions.retry` (with `retry_count`, `error_type`, `original_topic`, `next_retry_at`, etc.) and calculates exponential backoff (`next_retry = min( RETRY_DELAY_BASE_SECONDS * 2^(retry-1), ...)`). A standalone `services.worker.retry_consumer` reads the retry topic, waits until `next_retry_at` is reached (without busy looping), and either retries the insert or demotes to `transactions.dlq` after three attempts. Run `python -m services.worker.retry_consumer` alongside the main worker and ensure `transactions.retry` and `transactions.dlq` exist in Kafka; monitor the retry-attempt logs for timing/aging of each envelope.

Structured logging is enabled via `structlog`, so all services emit JSON-friendly records (`event_id`, `request_id`, etc.) to make tracing and observability easier when you add Prometheus/Grafana drivers later.

---

## Option B: Run API + Worker on host (macOS)

Run these in order (from project root). Start Docker for Kafka + Postgres only; run API and worker locally.

```bash
# 1) Start Docker (infra only; or use full stack from Option A and skip starting api/worker locally)
docker compose up -d

# 2) Create Kafka topic "events"
docker exec kafka kafka-topics --create --topic events --bootstrap-server localhost:9092 --partitions 1 --replication-factor 1

# 3) Create table events_raw (if not using db-init)
docker exec -i postgres psql -U postgres -d mydb -f - < database/schema.sql

# 4) Venv + install deps
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 5) Run worker (in this terminal; leave it running)
POSTGRES_DB=mydb python -m services.worker.worker

# In a second terminal (with .venv activated):
# 6) Run API
cd services/api && uvicorn main:app --reload --host 0.0.0.0 --port 8000

# 7) Test: emit an event
curl -s -X POST http://localhost:8000/emit \
  -H "Content-Type: application/json" \
  -d '{"event_type": "user_signup", "payload": {"user_id": "123", "email": "a@b.com"}}'

# 8) Verify row in Postgres
docker exec -it postgres psql -U postgres -d mydb -c "SELECT * FROM events_raw ORDER BY id DESC LIMIT 5;"
```

Expected: step 7 returns `{"status":"ok","event_id":"<uuid>"}`; step 8 shows one row.

---

## Environment variables (defaults)

| Variable | Default | Used by |
|----------|---------|---------|
| `KAFKA_BOOTSTRAP` | `localhost:9092` | API, Worker |
| `KAFKA_TOPIC` | `events` | API, Worker |
| `KAFKA_GROUP` | `events-worker` | Worker |
| `API_KEY` | empty (disabled) | API (`/emit` auth) |
| `RATE_LIMIT_WINDOW_SECONDS` | `60` | API |
| `RATE_LIMIT_MAX_REQUESTS` | `120` | API |
| `POSTGRES_HOST` | `localhost` | Worker |
| `POSTGRES_PORT` | `5432` | Worker |
| `POSTGRES_DB` | `postgres` | Worker |
| `POSTGRES_USER` | `postgres` | Worker |
| `POSTGRES_PASSWORD` | `postgres` | Worker |

If your Compose uses database `mydb`, set `POSTGRES_DB=mydb` when running the worker.

---

## Troubleshooting Kafka

If the API or worker cannot connect to Kafka (e.g. "NoBrokersAvailable" or timeout), check:

1. **Advertised listeners**  
   From the host (your Mac), clients must use the same host/port that Kafka advertises. This Compose uses `PLAINTEXT://localhost:9092`, so `KAFKA_BOOTSTRAP=localhost:9092` is correct. If you changed the Compose to use another host/port, set `KAFKA_BOOTSTRAP` to that.

2. **Test Kafka from inside the container**  
   Producer (type a JSON line and press Enter; Ctrl+C to exit):

   ```bash
   docker exec -it kafka kafka-console-producer --bootstrap-server localhost:9092 --topic events
   ```

   Consumer (in another terminal):

   ```bash
   docker exec -it kafka kafka-console-consumer --bootstrap-server localhost:9092 --topic events --from-beginning
   ```

   If producer/consumer work inside the container but the API on your Mac cannot connect, the broker is likely advertising an address that is not reachable from the host; keep `PLAINTEXT://localhost:9092` for local development.

---

## Project layout

```
services/
  api/
    main.py          # FastAPI, POST /emit → Kafka
    Dockerfile
  worker/
    worker.py        # Kafka consumer → Postgres
    Dockerfile
database/
  schema.sql         # events_raw table
docker-compose.yml   # Postgres, Kafka, api, worker, db-init, ...
requirements.txt
README.md
```
