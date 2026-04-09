from collections import defaultdict

from fastapi.testclient import TestClient

from services.api.main import app, get_kafka_producer, get_rate_limiter_dependency
import services.api.main as api_main


class DummyProducer:
    def __init__(self):
        self.sent = []

    def send(self, topic, value):
        self.sent.append((topic, value))

    def flush(self, timeout=5):
        return None


class DummyRateLimiter:
    def __init__(self, max_requests: int = 120):
        self.max_requests = max_requests
        self.calls: dict[str, int] = defaultdict(int)

    def allow(self, key: str) -> bool:
        self.calls[key] += 1
        return self.calls[key] <= self.max_requests


def set_test_dependencies(producer, rate_limiter):
    app.dependency_overrides[get_kafka_producer] = lambda: producer
    app.dependency_overrides[get_rate_limiter_dependency] = lambda: rate_limiter


def clear_test_dependencies():
    app.dependency_overrides.clear()


def test_emit_success_with_request_id():
    api_main.API_KEY = None
    producer = DummyProducer()
    rate_limiter = DummyRateLimiter()
    set_test_dependencies(producer, rate_limiter)

    try:
        client = TestClient(app)
        response = client.post(
            "/emit",
            json={"event_type": "user_signup", "payload": {"user_id": "123"}},
            headers={"X-Request-ID": "req-123"},
        )

        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ok"
        assert body["request_id"] == "req-123"
        assert producer.sent[0][0] == "events"
        assert producer.sent[0][1]["event_type"] == "user_signup"
        assert producer.sent[0][1]["schema_version"] == 1
    finally:
        clear_test_dependencies()


def test_emit_rejects_unknown_fields():
    api_main.API_KEY = None
    producer = DummyProducer()
    rate_limiter = DummyRateLimiter()
    set_test_dependencies(producer, rate_limiter)

    try:
        client = TestClient(app)
        response = client.post(
            "/emit",
            json={
                "event_type": "user_signup",
                "payload": {},
                "unexpected": "value",
            },
        )

        assert response.status_code == 422
    finally:
        clear_test_dependencies()


def test_emit_requires_api_key():
    api_main.API_KEY = "secret"
    producer = DummyProducer()
    rate_limiter = DummyRateLimiter()
    set_test_dependencies(producer, rate_limiter)

    try:
        client = TestClient(app)
        unauthorized = client.post(
            "/emit",
            json={"event_type": "user_signup", "payload": {"user_id": "123"}},
        )
        assert unauthorized.status_code == 401

        authorized = client.post(
            "/emit",
            json={"event_type": "user_signup", "payload": {"user_id": "123"}},
            headers={"X-API-Key": "secret"},
        )
        assert authorized.status_code == 200
    finally:
        api_main.API_KEY = None
        clear_test_dependencies()


def test_emit_rate_limited():
    api_main.API_KEY = None
    producer = DummyProducer()
    rate_limiter = DummyRateLimiter(max_requests=1)
    set_test_dependencies(producer, rate_limiter)

    try:
        client = TestClient(app)
        first = client.post(
            "/emit",
            json={"event_type": "user_signup", "payload": {"user_id": "123"}},
        )
        second = client.post(
            "/emit",
            json={"event_type": "user_signup", "payload": {"user_id": "124"}},
        )

        assert first.status_code == 200
        assert second.status_code == 429
    finally:
        clear_test_dependencies()
