"""
FastAPI service: accepts events and publishes to Kafka topic "events".
Run locally: uvicorn main:app --reload --host 0.0.0.0 --port 8000
"""
import json
import logging
import os
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from kafka import KafkaProducer
from pydantic import BaseModel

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
    event_type: str
    payload: dict


@app.get("/")
def root():
    return {"service": "event-emitter", "status": "ok"}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/emit")
def emit(request: EmitRequest):
    """
    Accept event_type + payload, assign event_id and created_at, publish to Kafka.
    """
    event_id = str(uuid4())
    created_at = datetime.now(timezone.utc).isoformat()

    message = {
        "event_id": event_id,
        "event_type": request.event_type,
        "payload": request.payload,
        "created_at": created_at,
    }

    try:
        producer = get_producer()
        producer.send(KAFKA_TOPIC, value=message)
        producer.flush(timeout=5)
        logger.info("Emitted event_id=%s type=%s", event_id, request.event_type)
        return {"status": "ok", "event_id": event_id}
    except Exception as e:
        logger.exception("Failed to publish to Kafka: %s", e)
        raise HTTPException(status_code=503, detail="Failed to publish event")
