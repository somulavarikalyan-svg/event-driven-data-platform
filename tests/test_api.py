from collections import defaultdict
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from services.api.main import (
    app,
    get_authenticated_user,
    get_kafka_producer,
    get_organization_context,
    get_rate_limiter_dependency,
    get_tenant_repository,
)
import services.api.main as api_main
from services.shared.tenancy import (
    OrganizationContext,
    UserContext,
    validate_tenant_event,
)

TEST_TENANT_SIGNING_SECRET = "test-tenant-signing-secret-for-tests-32"
TEST_ORGANIZATION_ID = UUID("d789a8e8-7932-4c8d-b8bd-d2559d85d663")
TEST_API_KEY_ID = UUID("a789a8e8-7932-4c8d-b8bd-d2559d85d663")
TEST_USER = UserContext(
    user_id=UUID("b789a8e8-7932-4c8d-b8bd-d2559d85d663"),
    email="admin@example.com",
)


@pytest.fixture(autouse=True)
def reset_test_dependencies(monkeypatch):
    monkeypatch.setattr(
        api_main,
        "TENANT_EVENT_SIGNING_SECRET",
        TEST_TENANT_SIGNING_SECRET,
    )
    app.dependency_overrides.clear()
    yield
    app.dependency_overrides.clear()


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
    app.dependency_overrides[get_organization_context] = lambda: OrganizationContext(
        organization_id=TEST_ORGANIZATION_ID,
        api_key_id=TEST_API_KEY_ID,
        scopes=frozenset({"events:write"}),
    )


def clear_test_dependencies():
    app.dependency_overrides.clear()


def test_emit_success_with_request_id():
    producer = DummyProducer()
    rate_limiter = DummyRateLimiter()
    set_test_dependencies(producer, rate_limiter)

    try:
        client = TestClient(app)
        response = client.post(
            "/emit",
            json={
                "event_type": "user_signup",
                "payload": {"user_id": "123", "tenant_id": "untrusted-tenant"},
            },
            headers={"X-Request-ID": "req-123"},
        )

        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ok"
        assert body["request_id"] == "req-123"
        assert producer.sent[0][0] == "events"
        assert producer.sent[0][1]["event_type"] == "user_signup"
        assert producer.sent[0][1]["schema_version"] == 1
        emitted_event = producer.sent[0][1]
        assert emitted_event["organization_id"] == str(TEST_ORGANIZATION_ID)
        assert emitted_event["payload"]["tenant_id"] == "untrusted-tenant"
        assert validate_tenant_event(
            emitted_event, TEST_TENANT_SIGNING_SECRET
        ) is None
    finally:
        clear_test_dependencies()


def test_emit_rejects_unknown_fields():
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
    class FakeTenantRepository:
        def authenticate_api_key(self, token):
            if token == "valid-key":
                return OrganizationContext(
                    organization_id=TEST_ORGANIZATION_ID,
                    api_key_id=TEST_API_KEY_ID,
                    scopes=frozenset({"events:write"}),
                )
            return None

    producer = DummyProducer()
    rate_limiter = DummyRateLimiter()
    set_test_dependencies(producer, rate_limiter)
    app.dependency_overrides.pop(get_organization_context)
    app.dependency_overrides[get_tenant_repository] = lambda: FakeTenantRepository()

    try:
        client = TestClient(app)
        unauthorized = client.post(
            "/emit",
            json={"event_type": "user_signup", "payload": {"user_id": "123"}},
        )
        assert unauthorized.status_code == 401

        invalid = client.post(
            "/emit",
            json={"event_type": "user_signup", "payload": {"user_id": "123"}},
            headers={"X-API-Key": "invalid-key"},
        )
        assert invalid.status_code == 401

        authorized = client.post(
            "/emit",
            json={"event_type": "user_signup", "payload": {"user_id": "123"}},
            headers={"X-API-Key": "valid-key"},
        )
        assert authorized.status_code == 200
    finally:
        clear_test_dependencies()


def test_emit_rate_limited():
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


def test_event_lookup_denies_cross_tenant_membership():
    other_organization_id = uuid4()

    class FakeTenantRepository:
        def membership_role(self, user_id, organization_id):
            return "viewer" if organization_id == TEST_ORGANIZATION_ID else None

        def get_event(self, organization_id, event_id):
            assert organization_id == TEST_ORGANIZATION_ID
            return {
                "event_id": event_id,
                "event_type": "order.created",
                "payload": {},
            }

    app.dependency_overrides[get_authenticated_user] = lambda: TEST_USER
    app.dependency_overrides[get_tenant_repository] = lambda: FakeTenantRepository()

    try:
        client = TestClient(app)
        denied = client.get(
            f"/organizations/{other_organization_id}/events/evt-private"
        )
        assert denied.status_code == 404

        allowed = client.get(
            f"/organizations/{TEST_ORGANIZATION_ID}/events/evt-private"
        )
        assert allowed.status_code == 200
        assert allowed.json()["event_id"] == "evt-private"
    finally:
        clear_test_dependencies()


def test_viewer_cannot_issue_organization_api_keys():
    class FakeTenantRepository:
        def membership_role(self, user_id, organization_id):
            return "viewer"

        def create_api_key(self, *args, **kwargs):
            raise AssertionError("Viewer must not issue API keys")

    app.dependency_overrides[get_authenticated_user] = lambda: TEST_USER
    app.dependency_overrides[get_tenant_repository] = lambda: FakeTenantRepository()

    try:
        client = TestClient(app)
        response = client.post(
            f"/organizations/{TEST_ORGANIZATION_ID}/api-keys",
            json={"name": "not-allowed"},
        )
        assert response.status_code == 403
    finally:
        clear_test_dependencies()
