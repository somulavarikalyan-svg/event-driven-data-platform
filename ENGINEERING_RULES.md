⚙️ ENGINEERING RULES — Implementation Guardrails

🎯 Purpose

This file defines how code must be written and structured.

All AI assistants MUST follow these rules.

⸻

🧱 SERVICE STRUCTURE

Each service MUST follow:

services/
ingestion/
worker/
retry_consumer/
decision_engine/
feature_store/

Each service must include:
	•	main.py
	•	dependencies.py
	•	service.py
	•	repository.py
	•	models.py

⸻

🔌 DEPENDENCY MANAGEMENT

Rules:
	•	No global mutable objects
	•	All dependencies must be injected

Use patterns like:
	•	get_kafka_producer()
	•	get_db_pool()
	•	get_redis_client()

Use @lru_cache or factory pattern

⸻

📦 EVENT PROCESSING RULES

Kafka Consumers

MUST:
	•	be non-blocking
	•	process messages independently
	•	handle retries externally (not inline sleep)

MUST NOT:
	•	sleep inside consumer loop
	•	block partition processing

⸻

Retry System

MUST:
	•	use exponential backoff + jitter
	•	include metadata:
	•	retry_count
	•	next_retry_at
	•	error_type
	•	original_topic

MUST NOT:
	•	retry infinitely
	•	block main consumer
	•	drop messages silently

⸻

Idempotency

MUST:
	•	check Redis before processing
	•	fallback to DB uniqueness

Key format:
processed:{event_id}

⸻

🧮 DATABASE RULES
	•	Use connection pooling
	•	No per-message connection creation
	•	Batch inserts where possible
	•	Always handle failures

⸻

⚡ PERFORMANCE RULES
	•	No synchronous Kafka flush per request
	•	No blocking I/O in hot paths
	•	Use async where beneficial

⸻

📊 LOGGING RULES

All logs MUST include:
	•	event_id
	•	service_name
	•	retry_count
	•	status
	•	latency

Format: JSON

⸻

📈 METRICS RULES

Must track:
	•	processed_events_total
	•	retry_events_total
	•	dlq_events_total
	•	latency

⸻

🧠 DESIGN PRINCIPLES

Always prioritize:
	1.	correctness
	2.	reliability
	3.	observability
	4.	scalability

NOT:
	•	shortcuts
	•	quick hacks
	•	premature optimization

⸻

🚫 STRICTLY FORBIDDEN
	•	global state
	•	blocking consumers
	•	silent failures
	•	tightly coupled services
	•	skipping retry/DLQ

⸻

✅ DEFINITION OF DONE

A feature is complete ONLY if:
	•	handles failure
	•	is observable
	•	is idempotent
	•	is testable
	•	follows architecture