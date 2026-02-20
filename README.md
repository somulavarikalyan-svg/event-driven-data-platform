# Event pipeline: FastAPI → Kafka → Worker → Postgres

Minimal local E2E pipeline. API and worker run on the host (macOS); Kafka and Postgres run in Docker.

**Definition of done:** FastAPI `POST /emit` → Kafka topic `events` → Worker consumes → inserts into `events_raw` → verify rows in Postgres.

---

## Copy-paste: run everything

Run these in order (from project root). Use the same database name as your Postgres container; this example uses `mydb` (change to `postgres` if your container uses that).

```bash
# 1) Start Docker Compose (if not already running)
docker compose up -d

# 2) Create Kafka topic "events"
docker exec kafka kafka-topics --create --topic events --bootstrap-server localhost:9092 --partitions 1 --replication-factor 1

# 3) Create table events_raw (this project's compose uses database "mydb")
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

Expected: step 7 returns `{"status":"ok","event_id":"<uuid>"}`; step 8 shows one row with that `event_id`, `event_type`, `payload`, `created_at`.

---

## Environment variables (defaults)

| Variable | Default | Used by |
|----------|---------|---------|
| `KAFKA_BOOTSTRAP` | `localhost:9092` | API, Worker |
| `KAFKA_TOPIC` | `events` | API, Worker |
| `KAFKA_GROUP` | `events-worker` | Worker |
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
  worker/
    worker.py        # Kafka consumer → Postgres
database/
  schema.sql         # events_raw table
requirements.txt
README.md
```
