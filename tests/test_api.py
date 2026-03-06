from fastapi.testclient import TestClient

from services.api.main import app
import services.api.main as api_main


class DummyProducer:
    def __init__(self):
        self.sent = []

    def send(self, topic, value):
        self.sent.append((topic, value))

    def flush(self, timeout=5):
        return None


def test_emit_success_with_request_id(monkeypatch):
    api_main.API_KEY = None
    api_main.RATE_LIMIT_WINDOW_SECONDS = 60
    api_main.RATE_LIMIT_MAX_REQUESTS = 120
    api_main._rate_limit_store.clear()

    producer = DummyProducer()
    monkeypatch.setattr(api_main, "get_producer", lambda: producer)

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


def test_emit_rejects_unknown_fields():
    api_main.API_KEY = None
    api_main._rate_limit_store.clear()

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


def test_emit_requires_api_key(monkeypatch):
    api_main.API_KEY = "secret"
    api_main.RATE_LIMIT_WINDOW_SECONDS = 60
    api_main.RATE_LIMIT_MAX_REQUESTS = 120
    api_main._rate_limit_store.clear()

    producer = DummyProducer()
    monkeypatch.setattr(api_main, "get_producer", lambda: producer)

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

    api_main.API_KEY = None


def test_emit_rate_limited(monkeypatch):
    api_main.API_KEY = None
    api_main.RATE_LIMIT_WINDOW_SECONDS = 60
    api_main.RATE_LIMIT_MAX_REQUESTS = 1
    api_main._rate_limit_store.clear()

    producer = DummyProducer()
    monkeypatch.setattr(api_main, "get_producer", lambda: producer)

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

    api_main.RATE_LIMIT_MAX_REQUESTS = 120
