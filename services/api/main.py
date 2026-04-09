"""FastAPI service: accepts events and publishes to Kafka."""
import json
import os
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any
from uuid import uuid4

import logging
import sys
import structlog
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from kafka import KafkaProducer
from pydantic import BaseModel, ConfigDict, Field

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
API_KEY = os.getenv("API_KEY")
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
def get_rate_limiter() -> RateLimiter:
    return RateLimiter(RATE_LIMIT_WINDOW_SECONDS, RATE_LIMIT_MAX_REQUESTS)


def get_rate_limiter_dependency(rate_limiter: RateLimiter = Depends(get_rate_limiter)) -> RateLimiter:
    return rate_limiter


class EmitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_type: str = Field(min_length=1, max_length=100)
    payload: dict[str, Any]
    schema_version: int = Field(default=1, ge=1)


@app.get("/")
def root():
    return {"service": "event-emitter", "status": "ok"}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/emit")
def emit(
    request: EmitRequest,
    http_request: Request,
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

    try:
        producer.send(KAFKA_TOPIC, value=message)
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


@app.middleware("http")
async def add_request_id(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or str(uuid4())
    request.state.request_id = request_id

    if request.url.path == "/emit" and API_KEY:
        provided_key = request.headers.get("X-API-Key")
        if provided_key != API_KEY:
            return JSONResponse(status_code=401, content={"detail": "Unauthorized"})

    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response
