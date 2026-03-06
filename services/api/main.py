"""FastAPI service: accepts events and publishes to Kafka."""
import json
import logging
import os
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from kafka import KafkaProducer
from pydantic import BaseModel, ConfigDict, Field

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

app = FastAPI(title="Event Emitter API")

KAFKA_BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP", "localhost:9092")
KAFKA_TOPIC = os.getenv("KAFKA_TOPIC", "events")

_producer: KafkaProducer | None = None


def get_producer() -> KafkaProducer:
    global _producer
    if _producer is None:
        _producer = KafkaProducer(
            bootstrap_servers=KAFKA_BOOTSTRAP.split(","),
            value_serializer=lambda v: json.dumps(v).encode("utf-8"),
        )
        logger.info("Kafka producer connected to %s", KAFKA_BOOTSTRAP)
    return _producer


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
def emit(request: EmitRequest, http_request: Request):
    """
    Accept event_type + payload, assign event_id and created_at, publish to Kafka.
    """
    event_id = str(uuid4())
    created_at = datetime.now(timezone.utc).isoformat()

    message = {
        "event_id": event_id,
        "event_type": request.event_type,
        "payload": request.payload,
        "schema_version": request.schema_version,
        "created_at": created_at,
        "request_id": getattr(http_request.state, "request_id", None),
    }

    try:
        producer = get_producer()
        producer.send(KAFKA_TOPIC, value=message)
        producer.flush(timeout=5)
        logger.info(
            json.dumps(
                {
                    "message": "event_emitted",
                    "event_id": event_id,
                    "event_type": request.event_type,
                    "schema_version": request.schema_version,
                    "request_id": message["request_id"],
                }
            )
        )
        return {
            "status": "ok",
            "event_id": event_id,
            "request_id": message["request_id"],
        }
    except Exception as e:
        logger.exception("Failed to publish to Kafka: %s", e)
        raise HTTPException(status_code=503, detail="Failed to publish event")


@app.middleware("http")
async def add_request_id(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or str(uuid4())
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response
