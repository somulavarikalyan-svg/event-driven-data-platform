import json
from types import SimpleNamespace
from unittest.mock import Mock

import psycopg
import pytest
from kafka.errors import KafkaTimeoutError

from services.worker import retry_consumer, worker
from services.shared.tenancy import sign_tenant_event, validate_tenant_event

TEST_TENANT_SIGNING_SECRET = "test-tenant-signing-secret-for-tests-32"


def run_consumer(
    monkeypatch,
    module,
    consumer_factory,
    topic,
    events,
    insert_event_side_effect,
    publish_succeeds=True,
):
    actions = []
    published = []
    messages = [
        SimpleNamespace(
            topic=topic,
            partition=0,
            offset=offset,
            value=json.dumps(event).encode(),
        )
        for offset, event in enumerate(events, start=10)
    ]

    class FakeConsumer:
        def __iter__(self):
            yield from messages

        def commit(self):
            actions.append("commit")

    class FakeFuture:
        def get(self, timeout=None):
            actions.append("publish_ack")
            if not publish_succeeds:
                raise KafkaTimeoutError("Kafka delivery failed")

    class FakeProducer:
        def send(self, target_topic, value):
            published.append((target_topic, value))
            return FakeFuture()

    repository = SimpleNamespace(
        insert_event=Mock(side_effect=insert_event_side_effect),
        reset_connection=lambda: actions.append("reset_connection"),
    )

    monkeypatch.setattr(module, consumer_factory, lambda: FakeConsumer())
    monkeypatch.setattr(module, "EventRepository", lambda factory: repository)
    monkeypatch.setattr(
        module,
        "get_postgres_connection_factory",
        lambda: SimpleNamespace(connect=lambda: None),
    )
    monkeypatch.setattr(module, "get_kafka_producer", lambda: FakeProducer())
    monkeypatch.setattr(
        module, "TENANT_EVENT_SIGNING_SECRET", TEST_TENANT_SIGNING_SECRET
    )

    return actions, published, repository


def make_event(event_id="evt-retry-1", **overrides):
    event = {
        "event_id": event_id,
        "organization_id": "d789a8e8-7932-4c8d-b8bd-d2559d85d663",
        "event_type": "order.created",
        "created_at": "2026-12-22T00:00:00+00:00",
        "payload": {"order_id": "order-1"},
    }
    event.update(overrides)
    return sign_tenant_event(event, TEST_TENANT_SIGNING_SECRET)


def test_worker_routes_database_failure_to_retry_topic(monkeypatch):
    actions, published, repository = run_consumer(
        monkeypatch,
        worker,
        "create_kafka_consumer",
        "events",
        [make_event()],
        psycopg.OperationalError("Database unavailable"),
    )

    worker.main()

    assert actions == ["reset_connection", "publish_ack", "commit"]
    assert repository.insert_event.call_count == 1
    target_topic, retry_event = published[0]
    assert target_topic == worker.KAFKA_RETRY_TOPIC
    assert retry_event["retry_count"] == 1
    assert retry_event["error_type"] == "OperationalError"
    assert retry_event["organization_id"] == make_event()["organization_id"]
    assert validate_tenant_event(retry_event, TEST_TENANT_SIGNING_SECRET) is None


def test_retry_consumer_recovers_event_and_commits(monkeypatch):
    actions, published, repository = run_consumer(
        monkeypatch,
        retry_consumer,
        "create_retry_consumer",
        retry_consumer.KAFKA_RETRY_TOPIC,
        [make_event(retry_count=1)],
        None,
    )
    repository.insert_event.return_value = True

    retry_consumer.main()

    assert repository.insert_event.call_count == 1
    assert actions == ["commit"]
    assert published == []


def test_retry_consumer_sends_exhausted_event_to_dlq(monkeypatch):
    actions, published, repository = run_consumer(
        monkeypatch,
        retry_consumer,
        "create_retry_consumer",
        retry_consumer.KAFKA_RETRY_TOPIC,
        [make_event(retry_count=retry_consumer.RETRY_LIMIT)],
        psycopg.OperationalError("Database unavailable"),
    )

    retry_consumer.main()

    assert repository.insert_event.call_count == 1
    assert actions == ["reset_connection", "publish_ack", "commit"]
    target_topic, dlq_event = published[0]
    assert target_topic == retry_consumer.KAFKA_DLQ_TOPIC
    assert dlq_event["retry_count"] == retry_consumer.RETRY_LIMIT + 1
    assert dlq_event["organization_id"] == make_event()["organization_id"]
    assert validate_tenant_event(dlq_event, TEST_TENANT_SIGNING_SECRET) is None


@pytest.mark.parametrize(
    ("module", "consumer_factory", "topic"),
    [
        (worker, "create_kafka_consumer", "events"),
        (
            retry_consumer,
            "create_retry_consumer",
            retry_consumer.KAFKA_RETRY_TOPIC,
        ),
    ],
)
def test_duplicate_delivery_is_committed_without_republishing(
    monkeypatch,
    module,
    consumer_factory,
    topic,
):
    event = make_event()
    actions, published, repository = run_consumer(
        monkeypatch,
        module,
        consumer_factory,
        topic,
        [event, event],
        [True, False],
    )

    module.main()

    assert repository.insert_event.call_count == 2
    assert actions == ["commit", "commit"]
    assert published == []
