"""Shared worker utilities: Kafka factories, repository, and message helpers."""
import base64
import json
from datetime import datetime, timezone, timedelta
from typing import Any, Callable, Protocol, cast

import psycopg
from kafka import KafkaConsumer, KafkaProducer
from psycopg.rows import DictRow, dict_row
from psycopg.types.json import Jsonb

MAX_QUARANTINE_MESSAGE_BYTES = 4096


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
        self._host = host
        self._port = port
        self._db = db
        self._user = user
        self._password = password

    def connect(self) -> psycopg.Connection[DictRow]:
        return cast(
            psycopg.Connection[DictRow],
            psycopg.connect(
                host=self._host,
                port=self._port,
                dbname=self._db,
                user=self._user,
                password=self._password,
                row_factory=cast(Any, dict_row),
            ),
        )


class EventConnection(Protocol):
    @property
    def closed(self) -> bool: ...

    def cursor(self) -> Any: ...

    def commit(self) -> None: ...

    def close(self) -> None: ...


class EventRepository:
    def __init__(
        self,
        connection_factory: Callable[[], EventConnection],
    ):
        self._connection_factory = connection_factory
        self._conn: EventConnection | None = None

    def _ensure_connection(self) -> EventConnection:
        if self._conn is None or self._conn.closed:
            self._conn = self._connection_factory()
        return self._conn

    def insert_event(
        self,
        organization_id: str,
        event_id: str,
        event_type: str,
        payload: dict,
        created_at: str,
    ) -> bool:
        conn = self._ensure_connection()
        with conn.cursor() as cur:
            cur.execute(
                """
            INSERT INTO events_raw
                (organization_id, event_id, event_type, payload, created_at)
            VALUES (%s, %s, %s, %s, %s::timestamptz)
            ON CONFLICT (organization_id, event_id) DO NOTHING
            """,
                (
                    organization_id,
                    event_id,
                    event_type,
                    Jsonb(payload),
                    created_at,
                ),
            )
            inserted = cur.rowcount == 1
        conn.commit()
        return inserted

    def reset_connection(self) -> None:
        if self._conn is not None and not self._conn.closed:
            self._conn.close()
        self._conn = None


def parse_message(raw_value: bytes | None) -> tuple[dict | None, str | None]:
    if not isinstance(raw_value, bytes):
        return None, "invalid_json"
    try:
        payload = json.loads(raw_value.decode("utf-8"))
    except (ValueError, RecursionError):
        return None, "invalid_json"
    if not isinstance(payload, dict):
        return None, "invalid_event_shape"
    return payload, None


def process_message(raw_value: bytes) -> dict | None:
    payload, error = parse_message(raw_value)
    return payload if error is None else None


def validate_event(payload: dict, *, retry_message: bool = False) -> str | None:
    required_fields = ("event_id", "event_type", "created_at")
    missing_fields = [field for field in required_fields if field not in payload]
    if missing_fields:
        return "missing_required_fields"
    invalid_fields = [
        field
        for field in required_fields
        if not isinstance(payload[field], str) or not payload[field].strip()
    ]
    if invalid_fields:
        return "invalid_required_fields"
    try:
        datetime.fromisoformat(payload["created_at"])
    except ValueError:
        return "invalid_created_at"
    if not isinstance(payload.get("payload"), dict):
        return "invalid_payload"

    retry_count = payload.get("retry_count", 0)
    if (
        isinstance(retry_count, bool)
        or not isinstance(retry_count, int)
        or retry_count < 0
    ):
        return "invalid_retry_count"

    if retry_message and payload.get("next_retry_at") is not None:
        next_retry_at = payload["next_retry_at"]
        if not isinstance(next_retry_at, str):
            return "invalid_retry_metadata"
        try:
            ready_at = datetime.fromisoformat(next_retry_at)
        except ValueError:
            return "invalid_retry_metadata"
        if ready_at.utcoffset() is None:
            return "invalid_retry_metadata"

    return None


def quarantine_message(producer, dlq_topic: str, message, reason_code: str) -> None:
    raw_value = message.value
    raw_bytes = raw_value if isinstance(raw_value, bytes) else b""
    original_message = {
        "encoding": "base64",
        "data": base64.b64encode(
            raw_bytes[:MAX_QUARANTINE_MESSAGE_BYTES]
        ).decode("ascii"),
        "original_size_bytes": len(raw_bytes) if raw_value is not None else None,
        "truncated": len(raw_bytes) > MAX_QUARANTINE_MESSAGE_BYTES,
        "is_null": raw_value is None,
    }
    quarantine_event = {
        "reason_code": reason_code,
        "source_topic": message.topic,
        "source_partition": message.partition,
        "source_offset": message.offset,
        "quarantined_at": datetime.now(timezone.utc).isoformat(),
        "original_message": original_message,
    }
    producer.send(dlq_topic, value=quarantine_event).get()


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
        "organization_id": event.get("organization_id"),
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
