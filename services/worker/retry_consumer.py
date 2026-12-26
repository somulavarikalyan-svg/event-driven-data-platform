"""Consumer that reprocesses events from the retry topic and routes to DLQ when needed."""
import logging
import os
import sys
import time
from datetime import datetime, timezone
from functools import lru_cache

import structlog
from kafka import TopicPartition
from kafka.errors import KafkaError
import psycopg

from services.worker.common import (
    EventRepository,
    KafkaConsumerFactory,
    KafkaProducerFactory,
    PostgresConnectionFactory,
    build_retry_payload,
    calculate_next_retry_at,
    parse_message,
    quarantine_message,
    validate_event,
)
from services.shared.tenancy import sign_tenant_event, validate_tenant_event

structlog.configure(
    processors=[
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.JSONRenderer(),
    ],
    logger_factory=structlog.stdlib.LoggerFactory(),
    wrapper_class=structlog.stdlib.BoundLogger,
    cache_logger_on_first_use=True,
)
logger = structlog.get_logger("services.worker.retry")
logging.basicConfig(
    stream=sys.stdout,
    level=logging.INFO,
    format="%(message)s",
)

KAFKA_BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP", "localhost:9092")
KAFKA_RETRY_TOPIC = os.getenv("KAFKA_RETRY_TOPIC", "transactions.retry")
KAFKA_DLQ_TOPIC = os.getenv("KAFKA_DLQ_TOPIC", "transactions.dlq")
KAFKA_RETRY_GROUP = os.getenv("KAFKA_RETRY_GROUP", "transactions-retry-group")
RETRY_LIMIT = int(os.getenv("RETRY_LIMIT", "3"))
RETRY_DELAY_BASE_SECONDS = float(os.getenv("RETRY_DELAY_BASE_SECONDS", "5"))

POSTGRES_HOST = os.getenv("POSTGRES_HOST", "localhost")
POSTGRES_PORT = os.getenv("POSTGRES_PORT", "5432")
POSTGRES_DB = os.getenv("POSTGRES_DB", "postgres")
POSTGRES_USER = os.getenv("POSTGRES_USER", "postgres")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD", "postgres")
TENANT_EVENT_SIGNING_SECRET = os.getenv("TENANT_EVENT_SIGNING_SECRET", "")


@lru_cache(maxsize=1)
def get_retry_consumer_factory() -> KafkaConsumerFactory:
    return KafkaConsumerFactory(KAFKA_BOOTSTRAP, KAFKA_RETRY_TOPIC, KAFKA_RETRY_GROUP)


def create_retry_consumer(factory: KafkaConsumerFactory | None = None):
    return (factory or get_retry_consumer_factory()).create()


@lru_cache(maxsize=1)
def get_postgres_connection_factory() -> PostgresConnectionFactory:
    return PostgresConnectionFactory(
        POSTGRES_HOST,
        POSTGRES_PORT,
        POSTGRES_DB,
        POSTGRES_USER,
        POSTGRES_PASSWORD,
    )


@lru_cache(maxsize=1)
def get_kafka_producer_factory() -> KafkaProducerFactory:
    return KafkaProducerFactory(KAFKA_BOOTSTRAP)


def get_kafka_producer(factory: KafkaProducerFactory | None = None):
    return (factory or get_kafka_producer_factory()).get()


def schedule_retry_or_dlq(producer, event: dict, error_type: str):
    next_retry = event.get("retry_count", 0) + 1
    next_retry_at = calculate_next_retry_at(next_retry, RETRY_DELAY_BASE_SECONDS)
    target_topic = KAFKA_DLQ_TOPIC if next_retry > RETRY_LIMIT else KAFKA_RETRY_TOPIC
    payload = build_retry_payload(
        event,
        next_retry,
        error_type,
        event.get("original_topic", KAFKA_RETRY_TOPIC),
        KAFKA_RETRY_TOPIC,
        next_retry_at,
    )
    signed_payload = sign_tenant_event(payload, TENANT_EVENT_SIGNING_SECRET)
    producer.send(target_topic, value=signed_payload).get()
    return target_topic, next_retry, next_retry_at


def main():
    if len(TENANT_EVENT_SIGNING_SECRET.encode("utf-8")) < 32:
        logger.error("tenant_event_signing_secret_missing_or_too_short")
        sys.exit(1)

    logger.info(
        "starting_retry_consumer",
        bootstrap=KAFKA_BOOTSTRAP,
        topic=KAFKA_RETRY_TOPIC,
        group=KAFKA_RETRY_GROUP,
    )

    consumer = None
    for attempt in range(1, 4):
        try:
            consumer = create_retry_consumer()
            logger.info("retry_kafka_connected", attempt=attempt)
            break
        except KafkaError as err:
            logger.error("retry_kafka_connection_failed", attempt=attempt, detail=str(err))
            if attempt == 3:
                sys.exit(1)
            time.sleep(5)
    if consumer is None:
        sys.exit(1)

    repository = EventRepository(get_postgres_connection_factory().connect)
    producer = get_kafka_producer()

    for message in consumer:
        payload, reason_code = parse_message(message.value)
        if payload is None and reason_code is None:
            reason_code = "invalid_event_shape"
        if payload is not None and reason_code is None:
            reason_code = validate_event(payload, retry_message=True)
        if payload is not None and reason_code is None:
            reason_code = validate_tenant_event(
                payload, TENANT_EVENT_SIGNING_SECRET
            )
        if reason_code is not None or payload is None:
            quarantine_reason = reason_code or "invalid_event_shape"
            quarantine_message(
                producer, KAFKA_DLQ_TOPIC, message, quarantine_reason
            )
            logger.warning(
                "retry_event_quarantined",
                reason_code=quarantine_reason,
                topic=message.topic,
                partition=message.partition,
                offset=message.offset,
            )
            consumer.commit()
            continue

        event_id = payload["event_id"]
        event_type = payload["event_type"]
        created_at = payload["created_at"]
        pl = payload["payload"]
        next_retry_at_raw = payload.get("next_retry_at")

        if next_retry_at_raw:
            ready_at = datetime.fromisoformat(next_retry_at_raw)
        else:
            ready_at = datetime.now(timezone.utc)

        now = datetime.now(timezone.utc)
        if ready_at > now:
            wait_seconds = (ready_at - now).total_seconds()
            sleep_seconds = max(min(wait_seconds, 1.0), 0.1)
            logger.info(
                "retry_not_ready",
                event_id=event_id,
                wait_seconds=wait_seconds,
            )
            time.sleep(sleep_seconds)
            tp = TopicPartition(message.topic, message.partition)
            consumer.seek(tp, message.offset)
            continue

        if not all([event_id, event_type, created_at]):
            logger.warning(
                "retry_missing_fields",
                topic=message.topic,
                partition=message.partition,
                offset=message.offset,
            )
            consumer.commit()
            continue

        event_logger = logger.bind(
            event_id=event_id,
            event_type=event_type,
            topic=message.topic,
            partition=message.partition,
            offset=message.offset,
            retry_count=payload.get("retry_count", 0),
        )

        try:
            inserted = repository.insert_event(
                payload["organization_id"],
                event_id,
                event_type,
                pl,
                created_at,
            )
            status = "inserted" if inserted else "duplicate"
            event_logger.info("retry_event_processed", status=status)
            consumer.commit()
        except (psycopg.Error, KafkaError) as err:
            repository.reset_connection()
            target_topic, next_retry, next_retry_at = schedule_retry_or_dlq(
                producer, payload, type(err).__name__
            )
            event_logger.error(
                "retry_event_failed",
                status="dlq" if next_retry > RETRY_LIMIT else "retry",
                target_topic=target_topic,
                retry_count=next_retry,
                error_type=type(err).__name__,
                next_retry_at=next_retry_at,
            )
            consumer.commit()


if __name__ == "__main__":
    main()
