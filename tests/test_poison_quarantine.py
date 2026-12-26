import base64
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from kafka.errors import KafkaTimeoutError

from services.worker import retry_consumer, worker
from services.worker.common import MAX_QUARANTINE_MESSAGE_BYTES
from services.shared.tenancy import sign_tenant_event

TEST_TENANT_SIGNING_SECRET = "test-tenant-signing-secret-for-tests-32"


@pytest.fixture(
    params=[
        (worker, "create_kafka_consumer", "events"),
        (
            retry_consumer,
            "create_retry_consumer",
            retry_consumer.KAFKA_RETRY_TOPIC,
        ),
    ],
)
def consumer_case(request):
    return request.param


def run_message(
    monkeypatch,
    module,
    consumer_factory,
    topic,
    raw_value,
    *,
    publish_succeeds=True,
    insert_result=True,
):
    actions = []
    published = []
    message = SimpleNamespace(
        topic=topic,
        partition=2,
        offset=17,
        value=raw_value,
    )

    class FakeConsumer:
        def __iter__(self):
            yield message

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

    repository = Mock()
    repository.insert_event.return_value = insert_result
    repository.reset_connection = Mock()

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


def make_event():
    return sign_tenant_event({
        "event_id": "evt-valid-1",
        "organization_id": "d789a8e8-7932-4c8d-b8bd-d2559d85d663",
        "event_type": "order.created",
        "created_at": "2026-12-22T00:00:00+00:00",
        "payload": {"order_id": "order-1"},
    }, TEST_TENANT_SIGNING_SECRET)


@pytest.mark.parametrize(
    ("raw_value", "reason_code"),
    [
        (b"\xffnot-json", "invalid_json"),
        (
            b"[" * 10000 + b"0" + b"]" * 10000,
            "invalid_json",
        ),
        (
            b"[" * 1100 + b"0" + b"]" * 1100,
            "invalid_event_shape",
        ),
        (b"[]", "invalid_event_shape"),
        (b'"unexpected-string"', "invalid_event_shape"),
        (b"42", "invalid_event_shape"),
        (b"true", "invalid_event_shape"),
        (b"null", "invalid_event_shape"),
        (b"9" * 5000, "invalid_json"),
        (
            json.dumps(
                {
                    "event_id": "evt-no-tenant",
                    "event_type": "order.created",
                    "created_at": "2026-12-22T00:00:00+00:00",
                    "payload": {},
                }
            ).encode(),
            "missing_tenant_context",
        ),
        (
            json.dumps(
                {
                    "event_id": "evt-no-signature",
                    "organization_id": "d789a8e8-7932-4c8d-b8bd-d2559d85d663",
                    "event_type": "order.created",
                    "created_at": "2026-12-22T00:00:00+00:00",
                    "payload": {},
                }
            ).encode(),
            "missing_tenant_signature",
        ),
        (
            json.dumps({**make_event(), "_tenant_signature": "0" * 64}).encode(),
            "invalid_tenant_signature",
        ),
        (
            b'{"event_id":"evt-missing","event_type":"order.created",'
            b'"tenant_id":"untrusted-tenant"}',
            "missing_required_fields",
        ),
        (
            json.dumps({**make_event(), "created_at": "not-a-timestamp"}).encode(),
            "invalid_created_at",
        ),
    ],
)
def test_invalid_messages_are_quarantined_and_committed_after_ack(
    monkeypatch,
    caplog,
    consumer_case,
    raw_value,
    reason_code,
):
    module, consumer_factory, topic = consumer_case
    actions, published, repository = run_message(
        monkeypatch, module, consumer_factory, topic, raw_value
    )

    module.main()

    assert actions == ["publish_ack", "commit"]
    assert repository.insert_event.call_count == 0
    target_topic, quarantine = published[0]
    assert target_topic == module.KAFKA_DLQ_TOPIC
    assert quarantine["reason_code"] == reason_code
    assert quarantine["source_topic"] == topic
    assert quarantine["source_partition"] == 2
    assert quarantine["source_offset"] == 17
    assert "tenant_id" not in quarantine
    if b"untrusted-tenant" in raw_value:
        assert "untrusted-tenant" not in caplog.text
    original_message = quarantine["original_message"]
    assert base64.b64decode(original_message["data"]) == raw_value[
        :MAX_QUARANTINE_MESSAGE_BYTES
    ]
    assert original_message["original_size_bytes"] == len(raw_value)
    assert original_message["truncated"] is (
        len(raw_value) > MAX_QUARANTINE_MESSAGE_BYTES
    )


@pytest.mark.parametrize(
    ("raw_value", "reason_code"),
    [
        (
            json.dumps(
                {**make_event(), "retry_count": "not-an-integer"}
            ).encode(),
            "invalid_retry_count",
        ),
        (
            json.dumps(
                {**make_event(), "next_retry_at": "not-a-timestamp"}
            ).encode(),
            "invalid_retry_metadata",
        ),
    ],
)
def test_invalid_retry_metadata_is_quarantined(
    monkeypatch,
    raw_value,
    reason_code,
):
    actions, published, repository = run_message(
        monkeypatch,
        retry_consumer,
        "create_retry_consumer",
        retry_consumer.KAFKA_RETRY_TOPIC,
        raw_value,
    )

    retry_consumer.main()

    assert actions == ["publish_ack", "commit"]
    assert repository.insert_event.call_count == 0
    assert published[0][1]["reason_code"] == reason_code


def test_quarantine_bounds_original_message_representation(monkeypatch):
    raw_value = b"x" * (MAX_QUARANTINE_MESSAGE_BYTES + 100)
    actions, published, _ = run_message(
        monkeypatch,
        worker,
        "create_kafka_consumer",
        "events",
        raw_value,
    )

    worker.main()

    original = published[0][1]["original_message"]
    assert len(base64.b64decode(original["data"])) == MAX_QUARANTINE_MESSAGE_BYTES
    assert original["original_size_bytes"] == len(raw_value)
    assert original["truncated"] is True
    assert actions == ["publish_ack", "commit"]


@pytest.mark.parametrize("publish_succeeds", [True, False])
def test_failed_dlq_publish_does_not_commit(
    monkeypatch,
    consumer_case,
    publish_succeeds,
):
    module, consumer_factory, topic = consumer_case
    actions, published, repository = run_message(
        monkeypatch,
        module,
        consumer_factory,
        topic,
        b"not-json",
        publish_succeeds=publish_succeeds,
    )

    if publish_succeeds:
        module.main()
        assert actions == ["publish_ack", "commit"]
    else:
        with pytest.raises(KafkaTimeoutError):
            module.main()
        assert actions == ["publish_ack"]

    assert repository.insert_event.call_count == 0
    assert published[0][0] == module.KAFKA_DLQ_TOPIC


def test_valid_events_continue_through_normal_processing(
    monkeypatch,
    consumer_case,
):
    module, consumer_factory, topic = consumer_case
    raw_value = json.dumps(make_event()).encode()
    actions, published, repository = run_message(
        monkeypatch, module, consumer_factory, topic, raw_value
    )

    module.main()

    repository.insert_event.assert_called_once_with(
        "d789a8e8-7932-4c8d-b8bd-d2559d85d663",
        "evt-valid-1",
        "order.created",
        {"order_id": "order-1"},
        "2026-12-22T00:00:00+00:00",
    )
    assert actions == ["commit"]
    assert published == []
