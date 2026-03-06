"""
Worker: consumes from Kafka topic "events" and inserts into Postgres events_raw.
Run from project root: python -m services.worker.worker
Or from services/worker: python worker.py
"""
import json
import logging
import os
import sys
import time

from kafka import KafkaConsumer
from kafka.errors import KafkaError
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

KAFKA_BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP", "localhost:9092")
KAFKA_TOPIC = os.getenv("KAFKA_TOPIC", "events")
KAFKA_GROUP = os.getenv("KAFKA_GROUP", "events-worker")

POSTGRES_HOST = os.getenv("POSTGRES_HOST", "localhost")
POSTGRES_PORT = os.getenv("POSTGRES_PORT", "5432")
POSTGRES_DB = os.getenv("POSTGRES_DB", "postgres")
POSTGRES_USER = os.getenv("POSTGRES_USER", "postgres")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD", "postgres")


def get_pg_conn():
    return psycopg.connect(
        f"host={POSTGRES_HOST} port={POSTGRES_PORT} dbname={POSTGRES_DB} user={POSTGRES_USER} password={POSTGRES_PASSWORD}",
        row_factory=dict_row,
    )


def process_message(raw_value: bytes) -> dict | None:
    """Parse JSON safely. Returns None on failure."""
    try:
        return json.loads(raw_value.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        logger.warning("Invalid JSON: %s", e)
        return None


def insert_event(conn, event_id: str, event_type: str, payload: dict, created_at: str) -> bool:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO events_raw (event_id, event_type, payload, created_at)
            VALUES (%s, %s, %s, %s::timestamptz)
            ON CONFLICT (event_id) DO NOTHING
            """,
            (event_id, event_type, Jsonb(payload), created_at),
        )
        inserted = cur.rowcount == 1
    conn.commit()
    if inserted:
        logger.info("Inserted event_id=%s event_type=%s", event_id, event_type)
    else:
        logger.info("Skipped duplicate event_id=%s", event_id)
    return inserted


def main():
    logger.info(
        "Starting worker bootstrap=%s topic=%s group=%s",
        KAFKA_BOOTSTRAP,
        KAFKA_TOPIC,
        KAFKA_GROUP,
    )

    consumer = None
    for attempt in range(1, 4):
        try:
            consumer = KafkaConsumer(
                KAFKA_TOPIC,
                bootstrap_servers=KAFKA_BOOTSTRAP.split(","),
                group_id=KAFKA_GROUP,
                auto_offset_reset="earliest",
                enable_auto_commit=False,
            )
            logger.info("Connected to Kafka on attempt %s", attempt)
            break
        except KafkaError as e:
            logger.error("Kafka consumer failed (attempt %s/3): %s", attempt, e)
            if attempt == 3:
                sys.exit(1)
            time.sleep(5)
    if consumer is None:
        sys.exit(1)

    conn = None
    for message in consumer:
        payload = process_message(message.value)
        if payload is None:
            continue

        event_id = payload.get("event_id")
        event_type = payload.get("event_type")
        pl = payload.get("payload")
        created_at = payload.get("created_at")

        if not all([event_id, event_type, created_at]):
            logger.warning("Missing required fields in message, skipping")
            continue
        if pl is None:
            pl = {}

        try:
            if conn is None or conn.closed:
                conn = get_pg_conn()
            insert_event(conn, event_id, event_type, pl, created_at)
            consumer.commit()
        except psycopg.Error:
            if conn is not None and not conn.closed:
                conn.close()
                conn = None
            logger.exception("DB insert failed for event_id=%s", event_id)
        except KafkaError:
            logger.exception("Kafka commit failed for event_id=%s", event_id)


if __name__ == "__main__":
    main()
