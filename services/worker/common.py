"""Shared worker utilities: Kafka factories, repository, and message helpers."""
import json
from datetime import datetime, timezone, timedelta
from typing import Callable

import psycopg
from kafka import KafkaConsumer, KafkaProducer
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


class KafkaConsumerFactory:
    def __init__(self, bootstrap: str, topic: str, group: str):
        self._bootstrap = bootstrap
        self._topic = topic
        self._group = group

    def create(self) -> KafkaConsumer:
        return KafkaConsumer(
            self._topic,
            bootstrap_servers=self._bootstrap.split(","),
            group_id=self._group,
            auto_offset_reset="earliest",
            enable_auto_commit=False,
        )


class KafkaProducerFactory:
    def __init__(self, bootstrap: str):
        self._bootstrap = bootstrap
        self._producer: KafkaProducer | None = None

    def get(self) -> KafkaProducer:
        if self._producer is None:
            self._producer = KafkaProducer(
                bootstrap_servers=self._bootstrap.split(","),
                value_serializer=lambda v: json.dumps(v).encode("utf-8"),
            )
        return self._producer


class PostgresConnectionFactory:
    def __init__(self, host: str, port: str, db: str, user: str, password: str):
        self._conn_string = (
            f"host={host} port={port} dbname={db} user={user} password={password}"
        )

    def connect(self) -> psycopg.Connection:
        return psycopg.connect(self._conn_string, row_factory=dict_row)


class EventRepository:
    def __init__(self, connection_factory: Callable[[], psycopg.Connection]):
        self._connection_factory = connection_factory
        self._conn: psycopg.Connection | None = None

    def _ensure_connection(self) -> psycopg.Connection:
        if self._conn is None or self._conn.closed:
            self._conn = self._connection_factory()
        return self._conn

    def insert_event(
        self,
        event_id: str,
        event_type: str,
        payload: dict,
        created_at: str,
    ) -> bool:
        conn = self._ensure_connection()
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
        return inserted

    def reset_connection(self) -> None:
        if self._conn is not None and not self._conn.closed:
            self._conn.close()
        self._conn = None


def process_message(raw_value: bytes) -> dict | None:
    try:
        return json.loads(raw_value.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None


def calculate_next_retry_at(next_retry: int, base_delay_seconds: float) -> str:
    delay = base_delay_seconds * (2 ** (next_retry - 1)) if next_retry > 0 else base_delay_seconds
    next_run = datetime.now(timezone.utc) + timedelta(seconds=delay)
    return next_run.isoformat()


def build_retry_payload(
    event: dict,
    next_retry: int,
    error_type: str,
    original_topic: str,
    last_failed_topic: str,
    next_retry_at: str,
) -> dict:
    return {
        "event_id": event.get("event_id"),
        "event_type": event.get("event_type"),
        "payload": event.get("payload", {}),
        "schema_version": event.get("schema_version", 1),
        "created_at": event.get("created_at")
        or datetime.now(timezone.utc).isoformat(),
        "request_id": event.get("request_id"),
        "retry_count": next_retry,
        "error_type": error_type,
        "original_topic": original_topic,
        "last_failed_topic": last_failed_topic,
        "next_retry_at": next_retry_at,
    }
