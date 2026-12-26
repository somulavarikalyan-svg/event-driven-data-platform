import json
from types import SimpleNamespace
from unittest.mock import Mock

import psycopg
import pytest
from kafka.errors import KafkaTimeoutError

from services.worker import retry_consumer, worker
from services.shared.tenancy import sign_tenant_event

TEST_TENANT_SIGNING_SECRET = "test-tenant-signing-secret-for-tests-32"


@pytest.mark.parametrize(
    "module,consumer_factory,topic",
    [
        (worker, "create_kafka_consumer", "events"),
        (
            retry_consumer,
            "create_retry_consumer",
            "transactions.retry",
        ),
    ],
)
@pytest.mark.parametrize("publish_succeeds", [False, True])
def test_commit_only_after_publish_ack(
    monkeypatch,
    module,
    consumer_factory,
    topic,
    publish_succeeds,
):
    actions = []

    event = sign_tenant_event({
        "event_id": "evt-123",
        "organization_id": "d789a8e8-7932-4c8d-b8bd-d2559d85d663",
        "event_type": "order.created",
        "created_at": "2026-12-22T00:00:00+00:00",
        "payload": {"order_id": "order-1"},
    }, TEST_TENANT_SIGNING_SECRET)

    message = SimpleNamespace(
        topic=topic,
        partition=0,
        offset=10,
        value=json.dumps(event).encode(),
    )

    class FakeConsumer:
        def __iter__(self):
            yield message

        def commit(self):
            actions.append("commit")

    class FakeFuture:
        def get(self, timeout=None):
            actions.append("ack_check")
            if not publish_succeeds:
                raise KafkaTimeoutError("Kafka delivery failed")

    class FakeProducer:
        def send(self, topic, value):
            return FakeFuture()

    repository = Mock()
    repository.insert_event.side_effect = (
        psycopg.OperationalError("Database unavailable")
    )

    monkeypatch.setattr(
        module, consumer_factory, lambda: FakeConsumer()
    )
    monkeypatch.setattr(
        module, "EventRepository", lambda factory: repository
    )
    monkeypatch.setattr(
        module,
        "get_postgres_connection_factory",
        lambda: SimpleNamespace(connect=lambda: None),
    )
    monkeypatch.setattr(
        module, "get_kafka_producer", lambda: FakeProducer()
    )
    monkeypatch.setattr(
        module, "TENANT_EVENT_SIGNING_SECRET", TEST_TENANT_SIGNING_SECRET
    )

    if publish_succeeds:
        module.main()
        assert actions == ["ack_check", "commit"]
    else:
        with pytest.raises(KafkaTimeoutError):
            module.main()
        assert actions == ["ack_check"]
