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
