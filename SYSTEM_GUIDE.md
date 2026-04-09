# 🧠 SYSTEM GUIDE — Event-Driven Fraud Detection Platform

## 🎯 Purpose

This document defines the correct architecture, principles, and development direction for this project.

Any AI assistant (Codex, Copilot, etc.) MUST:
- Read this file before making changes
- Follow the architecture and priorities defined here
- Validate direction before implementing code

---

# 🏗️ TARGET SYSTEM ARCHITECTURE

This project is building a production-grade, event-driven fraud/risk detection system.

## Core Components

### 1. Ingestion Layer
- FastAPI service
- Accepts transactions/events
- Publishes to Kafka

### 2. Event Backbone
Kafka topics:

- transactions.raw
- transactions.validated
- transactions.features
- transactions.scored
- transactions.decisions
- transactions.retry
- transactions.dlq
- transactions.review
- feedback.labels

---

### 3. Processing Pipeline

Flow:

transactions.raw  
→ validation  
→ feature enrichment  
→ scoring (rules + ML)  
→ decision engine  
→ review / allow / block  

---

### 4. Reliability Layer

System MUST include:

- Non-blocking consumers
- Retry pipeline (transactions.retry)
- DLQ (transactions.dlq)
- Exponential backoff + jitter
- Idempotent processing
- No message loss

---

### 5. State & Infrastructure

- Redis:
  - rate limiting
  - idempotency
  - feature store (online)

- Postgres:
  - durable storage
  - idempotent inserts

- Kafka:
  - event streaming backbone

---

### 6. Fraud Decision System

Dual engine:

- Rules engine (deterministic)
- ML scoring (probabilistic)

Decision output:

- ALLOW
- BLOCK
- REVIEW

Rules override ML.

---

### 7. Feature Store

Must support:

- real-time features (Redis)
- rolling windows (velocity, averages)
- low latency (<10ms)

---

### 8. Feedback Loop

Separate service:

review decisions  
→ feedback.labels  
→ training pipeline  

Must NOT be coupled with inference logic.

---

### 9. Observability

System MUST include:

- structured logging (JSON)
- metrics (Prometheus style)
- health checks

Key metrics:

- processing latency
- retry rate
- DLQ rate
- Kafka lag
- decision distribution

---

# ⚙️ ENGINEERING PRINCIPLES

## 1. Non-Blocking Systems
- Never block Kafka consumers (no sleep loops)
- No synchronous flush per request

## 2. Idempotency First
- Every event must be safe to reprocess
- Use Redis + DB constraints

## 3. Separation of Concerns
- ingestion ≠ processing ≠ decision ≠ feedback
- no mixing responsibilities

## 4. No Global State
- No module-level mutable variables
- Use dependency injection

## 5. Backpressure Safety
- Retry must not overwhelm system
- Use backoff + jitter

## 6. Production > Prototype
- Avoid shortcuts that break at scale
- Always think about:
  - failure
  - scale
  - observability

---

# 🚫 WHAT NOT TO DO

- Do NOT block Kafka consumers with sleep
- Do NOT use in-memory rate limiting
- Do NOT tightly couple services
- Do NOT skip retry/DLQ handling
- Do NOT assume single-instance deployment
- Do NOT write logic without considering idempotency

---

# ✅ DEVELOPMENT PHASES (STRICT ORDER)

## Phase 1 (Current)
- Retry + DLQ pipeline
- Non-blocking retry consumer
- Backoff + jitter

## Phase 2
- Redis idempotency
- Redis rate limiter

## Phase 3
- Decision engine
- Feature store

## Phase 4
- Observability + metrics

---

# 🧠 HOW AI SHOULD OPERATE

Before making any change, AI MUST:

1. Understand current implementation
2. Compare with target architecture
3. Decide if direction is correct
4. Identify gaps
5. Suggest minimal, correct next step

AI MUST NOT:
- blindly generate code
- skip architectural validation
- over-engineer early

---

# 📌 SUCCESS CRITERIA

The system is correct if:

- Kafka pipeline is reliable and non-blocking
- Retry + DLQ prevents data loss
- Processing is idempotent
- Decision engine is isolated and testable
- Feature store provides low-latency context
- System is observable and debuggable
- Architecture scales horizontally

---

# 🔚 END OF GUID