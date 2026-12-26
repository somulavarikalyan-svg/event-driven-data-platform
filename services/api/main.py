"""FastAPI service: accepts events and publishes to Kafka."""
import json
import os
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any, Literal
from uuid import UUID, uuid4

import logging
import sys
import structlog
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from kafka import KafkaProducer
from pydantic import BaseModel, ConfigDict, Field

import psycopg
from services.shared.tenancy import (
    ROLE_PERMISSIONS,
    OrganizationContext,
    TenantRepository,
    UserContext,
    hash_password,
    sign_tenant_event,
)
from services.worker.common import PostgresConnectionFactory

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
logger = structlog.get_logger("services.api")
logging.basicConfig(
    stream=sys.stdout,
    level=logging.INFO,
    format="%(message)s",
)

app = FastAPI(title="Event Emitter API")

KAFKA_BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP", "localhost:9092")
KAFKA_TOPIC = os.getenv("KAFKA_TOPIC", "events")
POSTGRES_HOST = os.getenv("POSTGRES_HOST", "localhost")
POSTGRES_PORT = os.getenv("POSTGRES_PORT", "5432")
POSTGRES_DB = os.getenv("POSTGRES_DB", "postgres")
POSTGRES_USER = os.getenv("POSTGRES_USER", "postgres")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD", "postgres")
TENANT_EVENT_SIGNING_SECRET = os.getenv("TENANT_EVENT_SIGNING_SECRET", "")
RATE_LIMIT_WINDOW_SECONDS = int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60"))
RATE_LIMIT_MAX_REQUESTS = int(os.getenv("RATE_LIMIT_MAX_REQUESTS", "120"))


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
            logger.info("kafka_producer_connected", bootstrap=self._bootstrap)
        return self._producer


class RateLimiter:
    def __init__(self, window_seconds: int, max_requests: int) -> None:
        self._window_seconds = window_seconds
        self._max_requests = max_requests
        self._lock = threading.Lock()
        self._store: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = time.time()
        with self._lock:
            queue = self._store[key]
            while queue and queue[0] <= now - self._window_seconds:
                queue.popleft()
            if len(queue) >= self._max_requests:
                return False
            queue.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._store.clear()


@lru_cache(maxsize=1)
def get_kafka_producer_factory() -> KafkaProducerFactory:
    return KafkaProducerFactory(KAFKA_BOOTSTRAP)


def get_kafka_producer(
    factory: KafkaProducerFactory = Depends(get_kafka_producer_factory),
) -> KafkaProducer:
    return factory.get()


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
def get_tenant_repository() -> TenantRepository:
    return TenantRepository(get_postgres_connection_factory().connect)


@lru_cache(maxsize=1)
def get_rate_limiter() -> RateLimiter:
    return RateLimiter(RATE_LIMIT_WINDOW_SECONDS, RATE_LIMIT_MAX_REQUESTS)


def get_rate_limiter_dependency(rate_limiter: RateLimiter = Depends(get_rate_limiter)) -> RateLimiter:
    return rate_limiter


basic_auth = HTTPBasic(auto_error=False)


def get_organization_context(
    http_request: Request,
    repository: TenantRepository = Depends(get_tenant_repository),
    rate_limiter: RateLimiter = Depends(get_rate_limiter_dependency),
) -> OrganizationContext:
    client_ip = http_request.client.host if http_request.client else "unknown"
    if not rate_limiter.allow(f"api-key:{client_ip}"):
        raise HTTPException(status_code=429, detail="Rate limit exceeded")
    provided_key = http_request.headers.get("X-API-Key")
    if provided_key is None:
        raise HTTPException(status_code=401, detail="Unauthorized")
    try:
        context = repository.authenticate_api_key(provided_key)
    except psycopg.Error as error:
        logger.error(
            "organization_key_lookup_failed",
            error_type=type(error).__name__,
        )
        raise HTTPException(
            status_code=503,
            detail="Authentication temporarily unavailable",
        ) from error
    if context is None:
        raise HTTPException(status_code=401, detail="Unauthorized")
    return context


def get_authenticated_user(
    http_request: Request,
    credentials: HTTPBasicCredentials | None = Depends(basic_auth),
    repository: TenantRepository = Depends(get_tenant_repository),
    rate_limiter: RateLimiter = Depends(get_rate_limiter_dependency),
) -> UserContext:
    client_ip = http_request.client.host if http_request.client else "unknown"
    if not rate_limiter.allow(f"basic-auth:{client_ip}"):
        raise HTTPException(status_code=429, detail="Rate limit exceeded")
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Unauthorized",
            headers={"WWW-Authenticate": "Basic"},
        )
    try:
        user = repository.authenticate_user(credentials.username, credentials.password)
    except psycopg.Error as error:
        logger.error(
            "user_authentication_lookup_failed",
            error_type=type(error).__name__,
        )
        raise HTTPException(
            status_code=503,
            detail="Authentication temporarily unavailable",
        ) from error
    if user is None:
        raise HTTPException(
            status_code=401,
            detail="Unauthorized",
            headers={"WWW-Authenticate": "Basic"},
        )
    return user


def require_organization_permission(
    repository: TenantRepository,
    user: UserContext,
    organization_id: UUID,
    permission: str,
) -> None:
    try:
        role = repository.membership_role(user.user_id, organization_id)
    except psycopg.Error as error:
        logger.error(
            "organization_membership_lookup_failed",
            error_type=type(error).__name__,
        )
        raise HTTPException(
            status_code=503,
            detail="Authorization temporarily unavailable",
        ) from error
    if role is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    if permission not in ROLE_PERMISSIONS.get(role, frozenset()):
        raise HTTPException(status_code=403, detail="Forbidden")


class EmitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_type: str = Field(min_length=1, max_length=100)
    payload: dict[str, Any]
    schema_version: int = Field(default=1, ge=1)


class ApiKeyRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class MembershipRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str | None = Field(default=None, min_length=12, max_length=1024)
    role: Literal["admin", "operator", "viewer"]


@app.get("/")
def root():
    return {"service": "event-emitter", "status": "ok"}


@app.get("/health")
def health():
    if len(TENANT_EVENT_SIGNING_SECRET.encode("utf-8")) < 32:
        raise HTTPException(status_code=503, detail="Tenant signing is not configured")
    return {"status": "ok"}


@app.post("/emit")
def emit(
    request: EmitRequest,
    http_request: Request,
    organization: OrganizationContext = Depends(get_organization_context),
    producer: KafkaProducer = Depends(get_kafka_producer),
    rate_limiter: RateLimiter = Depends(get_rate_limiter_dependency),
):
    """
    Accept event_type + payload, assign event_id and created_at, publish to Kafka.
    """
    event_id = str(uuid4())
    created_at = datetime.now(timezone.utc).isoformat()

    request_id = getattr(http_request.state, "request_id", None)
    client_ip = http_request.client.host if http_request.client else "unknown"
    message = {
        "event_id": event_id,
        "event_type": request.event_type,
        "payload": request.payload,
        "schema_version": request.schema_version,
        "created_at": created_at,
        "request_id": request_id,
    }
    event_logger = logger.bind(
        event_id=event_id,
        event_type=request.event_type,
        schema_version=request.schema_version,
        request_id=request_id,
        client_ip=client_ip,
    )

    if not rate_limiter.allow(client_ip):
        event_logger.warning(
            "rate_limited",
            detail="rate limit exceeded",
            window_seconds=RATE_LIMIT_WINDOW_SECONDS,
            max_requests=RATE_LIMIT_MAX_REQUESTS,
        )
        raise HTTPException(status_code=429, detail="Rate limit exceeded")
    if "events:write" not in organization.scopes:
        raise HTTPException(status_code=403, detail="Forbidden")
    if len(TENANT_EVENT_SIGNING_SECRET.encode("utf-8")) < 32:
        logger.error("tenant_event_signing_secret_missing_or_too_short")
        raise HTTPException(
            status_code=503,
            detail="Event processing is not configured",
        )

    try:
        signed_message = sign_tenant_event(
            {
                **message,
                "organization_id": str(organization.organization_id),
            },
            TENANT_EVENT_SIGNING_SECRET,
        )
        producer.send(KAFKA_TOPIC, value=signed_message)
        producer.flush(timeout=5)
        event_logger.info(
            "event_emitted",
            topic=KAFKA_TOPIC,
            status="published",
        )
        return {
            "status": "ok",
            "event_id": event_id,
            "request_id": request_id,
        }
    except Exception as e:
        event_logger.error(
            "failed_publish",
            detail=str(e),
            exc_info=True,
        )
        raise HTTPException(status_code=503, detail="Failed to publish event")


@app.post("/organizations/{organization_id}/api-keys")
def create_organization_api_key(
    organization_id: UUID,
    request: ApiKeyRequest,
    response: Response,
    user: UserContext = Depends(get_authenticated_user),
    repository: TenantRepository = Depends(get_tenant_repository),
):
    require_organization_permission(
        repository,
        user,
        organization_id,
        "keys:manage",
    )
    try:
        token, key_id = repository.create_api_key(
            organization_id,
            request.name,
            created_by_user_id=user.user_id,
        )
    except psycopg.Error as error:
        logger.error(
            "organization_key_creation_failed",
            organization_id=str(organization_id),
            error_type=type(error).__name__,
        )
        raise HTTPException(
            status_code=503,
            detail="Key creation temporarily unavailable",
        ) from error
    logger.info(
        "organization_api_key_created",
        organization_id=str(organization_id),
        api_key_id=str(key_id),
        created_by_user_id=str(user.user_id),
    )
    response.headers["Cache-Control"] = "no-store"
    return {"api_key": token, "key_id": str(key_id)}


@app.delete("/organizations/{organization_id}/api-keys/{api_key_id}")
def revoke_organization_api_key(
    organization_id: UUID,
    api_key_id: UUID,
    user: UserContext = Depends(get_authenticated_user),
    repository: TenantRepository = Depends(get_tenant_repository),
):
    require_organization_permission(
        repository,
        user,
        organization_id,
        "keys:manage",
    )
    try:
        revoked = repository.revoke_api_key(organization_id, api_key_id)
    except psycopg.Error as error:
        logger.error(
            "organization_key_revocation_failed",
            organization_id=str(organization_id),
            api_key_id=str(api_key_id),
            error_type=type(error).__name__,
        )
        raise HTTPException(
            status_code=503,
            detail="Key revocation temporarily unavailable",
        ) from error
    if not revoked:
        raise HTTPException(status_code=404, detail="API key not found")
    return {"revoked": True}


@app.post("/organizations/{organization_id}/memberships")
def add_organization_member(
    organization_id: UUID,
    request: MembershipRequest,
    user: UserContext = Depends(get_authenticated_user),
    repository: TenantRepository = Depends(get_tenant_repository),
):
    require_organization_permission(
        repository,
        user,
        organization_id,
        "members:manage",
    )
    local_part, separator, domain = request.email.partition("@")
    if (
        not separator
        or not local_part
        or not domain
        or request.email.count("@") != 1
        or any(character.isspace() for character in request.email)
    ):
        raise HTTPException(status_code=422, detail="Invalid email address")
    try:
        password_hash = (
            hash_password(request.password) if request.password is not None else None
        )
        member_id = repository.add_member(
            organization_id,
            request.email,
            request.role,
            password_hash,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except psycopg.errors.UniqueViolation as error:
        raise HTTPException(
            status_code=409,
            detail="User is already a member of this organization",
        ) from error
    except psycopg.Error as error:
        logger.error(
            "organization_membership_creation_failed",
            organization_id=str(organization_id),
            error_type=type(error).__name__,
        )
        raise HTTPException(
            status_code=503,
            detail="Membership creation temporarily unavailable",
        ) from error
    return {"user_id": str(member_id), "role": request.role}


@app.get("/organizations/{organization_id}/events/{event_id}")
def get_organization_event(
    organization_id: UUID,
    event_id: str,
    user: UserContext = Depends(get_authenticated_user),
    repository: TenantRepository = Depends(get_tenant_repository),
):
    require_organization_permission(
        repository,
        user,
        organization_id,
        "events:read",
    )
    try:
        event = repository.get_event(organization_id, event_id)
    except psycopg.Error as error:
        logger.error(
            "organization_event_lookup_failed",
            organization_id=str(organization_id),
            error_type=type(error).__name__,
        )
        raise HTTPException(
            status_code=503,
            detail="Event lookup temporarily unavailable",
        ) from error
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")
    return event


@app.middleware("http")
async def add_request_id(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or str(uuid4())
    request.state.request_id = request_id

    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response
