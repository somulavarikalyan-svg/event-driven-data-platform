# EOP-008A backend integration inventory

Inspected 2026-12-25. This is a source inspection, not a claim of deployment or successful backend execution. No backend tests or infrastructure operations were run.

## Provenance and repository state

- Main workspace: `/Users/pavankalyan/projects/event-driven-data-platform`, branch `fix/zookeeper-volume-safety`, HEAD `090ac0f`.
- Feature workspace: `/Users/pavankalyan/projects/event-driven-data-platform-eop-007a`, branch `feat/eop-007a-event-explorer`, same HEAD, with uncommitted tenancy, Events, Failures, Replay, projector, dispatcher, migrations and tests.
- Other inspected worktrees: `event-driven-data-platform-eop-006-clean` (`feat/eop-006-tenant-foundation-clean`) and `event-driven-data-platform-zookeeper-infrastructure` (`fix/zookeeper-infrastructure`), both at `1a02c18`, both dirty.
- Branches and recent history were reviewed. The baseline includes the Kafka acknowledgement fix and ZooKeeper volume-safety commits. The newer contracts below are uncommitted feature-worktree source, not part of baseline `090ac0f`.
- Frontend starts from clean `090ac0f` on `feat/eop-008-frontend`, in `/Users/pavankalyan/projects/event-driven-data-platform-frontend`. No dirty backend content was copied.
- Live read-only `GET http://127.0.0.1:18000/openapi.json` succeeded. It exposes the tenancy foundation and legacy event detail but **none of the `/api/v1` routes below**. The running deployment is behind the inspected feature source. Its OpenAPI snapshot is `running-openapi.json`.

## Components reviewed

| Component            | Source and observed behavior                                                                                                                                                                                                                                                                                                                                                                             |
| -------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| API                  | `services/api/main.py`: FastAPI routes, Pydantic models, auth dependencies, rate limits, error handling and request IDs.                                                                                                                                                                                                                                                                                 |
| Identity and tenancy | `services/shared/tenancy.py`, `services/api/bootstrap.py`: local users, password verification, active-organization membership, hashed/revocable ingestion keys; bootstrap is CLI only.                                                                                                                                                                                                                   |
| Ingestion            | `/emit`: derives organization from `X-API-Key`, signs tenant envelope, assigns event ID and timestamp, publishes to Kafka. The inspected source uses send + flush; no browser ingestion UI is supplied.                                                                                                                                                                                                  |
| Workers              | `services/worker/{worker,retry_consumer,common}.py`: signature and payload validation, tenant-scoped uniqueness, persistence, retries, DLQ, poison quarantine. Retry backoff uses exponential delays; inspected retry consumer still sleeps inline. Do not infer Redis, nonblocking scheduling, pooling or jitter from engineering aspirations.                                                          |
| Failure history      | `services/worker/failure_history_projector.py`, `services/shared/failure_history.py`: separate consumer projects signed retry/DLQ records; DB uniqueness by source topic/partition/offset; commits offset after persistence; forged/unverified/quarantine records have no organization attribution and are excluded from tenant reads. No payload in public failure model.                               |
| Replay               | `services/api/replay_source.py`, `services/shared/replay_management.py`, `services/worker/replay_dispatcher.py`: reads exact retained source offsets without committing; validates identity/tenant; transactionally creates durable outbox jobs and audit records; organization-key and active-event uniqueness; leases, broker acknowledgement, ambiguous acknowledgement retries, downstream evidence. |
| Schema               | `database/schema.sql`, migrations `001_tenant_model.sql` through `004_replay_management.sql`: tenancy, event indexes, failure history, replay jobs/audit. Legacy data assigned to a suspended organization. Events unique on organization + event ID.                                                                                                                                                    |
| Development infra    | Main workspace `docker-compose.kraft.yml`, `KAFKA-KRAFT-DEV.md`, feature `docker-compose.kraft.replay.yml`, existing Compose and environment examples: isolated KRaft broker/API/Postgres ports 19092/18000/15432, distinct volumes; replay overlay adds projector/dispatcher. Base KRaft file is not present in the clean baseline. No service started/restarted or volumes modified.                   |
| Tests                | Event explorer, failure history, tenant security/integration, API, worker, retry/DLQ, publish acknowledgement and poison-quarantine suites reviewed. Coverage includes auth denial, tenant isolation, timestamp validation, oversized responses, projection idempotence, replay eligibility/idempotence, broker acknowledgements. Backend test results were not independently reproduced.                |

## Authentication and common semantics

All dashboard `/api/v1` routes use HTTP Basic (email/password) through `get_authenticated_user`, plus required query `organization_id` (UUID). `get_dashboard_organization_id` verifies active membership and `events:read` on every request. UI organization selection is a navigation hint, never authorization.

| Action                                                    | Viewer | Operator | Admin |
| --------------------------------------------------------- | ------ | -------- | ----- |
| Read Events, Failures, Replay jobs and replay eligibility | Yes    | Yes      | Yes   |
| Request replay (`events:write`)                           | No     | Yes      | Yes   |
| Create/revoke ingestion keys or add memberships           | No     | No       | Yes   |

Missing/invalid Basic credentials: 401 with `WWW-Authenticate: Basic`. No active membership: 404 `Organization not found`. Insufficient permission: 403. Invalid parameters: 422 (FastAPI validation array or string detail). Rate limit: 429. Database/authentication/authorization dependency failure: 503. Responses carry `X-Request-ID` from middleware. Error envelope is `{detail: string | object | validation-array}`; do not display arbitrary backend response contents as trusted UI markup.

List endpoints return `{items, total_count, limit, offset}`. `total_count` counts all matching records, not page length. Default limit 50, range 1–100; offset 0–10,000. Offset pagination can shift during concurrent inserts; it is not a cursor/snapshot. List bodies and event/failure detail bodies are limited to 1,048,576 serialized bytes (413). Lists, summaries and most details return `Cache-Control: no-store`; replay eligibility and legacy detail do not explicitly set this header in the inspected source. Client requests use no-store universally.

## Events: verified feature-source contract

`EventExplorerEvent = {event_id: string, event_type: string, payload: Record<string, unknown>, created_at: datetime}`. IDs are strings, not assumed UUIDs. No status, retry count, ingestion time, latency or processing success field.

| Endpoint                        | Parameters beyond organization_id                                                                                                                          | Response                                                |
| ------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------- |
| `GET /api/v1/events`            | `event_type?` exact match, length 1–100, nonblank; `created_after?` inclusive, `created_before?` exclusive; timezone-bearing timestamps; `limit`, `offset` | Event page                                              |
| `GET /api/v1/events/summary`    | Same filters, no pagination                                                                                                                                | `{event_count: integer >= 0, first_created_at: datetime | null, last_created_at: datetime | null}` |
| `GET /api/v1/events/{event_id}` | Path string length 1–512, nonblank                                                                                                                         | Event record or 404                                     |

Date bounds may be equal; after > before is 422. Ordering: `created_at DESC, id DESC` (database row ID is not exposed). Summary covers matching **persisted events**, not all accepted Kafka messages. Null timestamps represent an empty aggregate. No event-type enumeration or time-bucket metric endpoint is present. The frontend uses text entry and summary numbers only when returned by the API; no trend chart is invented.

## Failures: verified feature-source contract

`FailureHistoryItem`:

- `failure_id`: UUID; `event_id`, `event_type`: string|null.
- `failure_reason`: string; `error_category`: `database | kafka | validation | tenant_security | processing`.
- `retry_attempt`: integer >=1|null; `source_topic`: string; `source_partition`, `source_offset`: integer >=0.
- `failed_at`: datetime|null; `disposition`: `retry | dlq`; `event_persisted`: boolean (joined persisted-event evidence, not a processing status).

| Endpoint                            | Additional parameters                                                                                                                                                                        | Response                                                                                                   |
| ----------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------- |
| `GET /api/v1/failures`              | `event_id?` 1–512 nonblank; `event_type?` 1–100 nonblank; `error_category?`, `disposition?` as above; `failed_after?` inclusive, `failed_before?` exclusive, timezone required; limit/offset | Failure page                                                                                               |
| `GET /api/v1/failures/summary`      | Same filters, no pagination                                                                                                                                                                  | `{failure_count,retry_count,dlq_count,first_failed_at,last_failed_at}`; counts nonnegative, dates nullable |
| `GET /api/v1/failures/{failure_id}` | UUID path                                                                                                                                                                                    | Failure item or 404                                                                                        |

Ordering: failed_at DESC NULLS LAST, source_topic ASC, source_partition DESC, source_offset DESC, failure_id DESC. These are failure-history records, not distinct failing events. Retries can create multiple entries for one event. Database-only quarantine/unverified enum values are not public API values.

## Replay: verified feature-source contract

| Endpoint                                               | Additional input                                                                                                                     | Response                                                         |
| ------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------- |
| `GET /api/v1/failures/{failure_id}/replay-eligibility` | UUID path                                                                                                                            | `{failure_id: UUID, event_id: string                             | null, eligible: boolean, reason: string | null}`; read permission; records an audit attempt |
| `POST /api/v1/failures/{failure_id}/replay`            | UUID path; JSON exactly `{confirmed:true}`; `Idempotency-Key` header length 8–128, nonblank, no chars below ASCII 33; `events:write` | Replay job, 202 new / 200 reused; 409 ineligible or conflict     |
| `GET /api/v1/replays`                                  | limit/offset only                                                                                                                    | Replay job page; newest created_at then replay_job_id descending |
| `GET /api/v1/replays/{replay_job_id}`                  | UUID path                                                                                                                            | Replay job or 404                                                |

`ReplayJobResponse = {replay_job_id: UUID, event_id: string, source_failure_id: UUID, status, attempt_count: integer >=0, created_at: datetime, publish_acknowledged_at: datetime|null, last_error_type: string|null, downstream_persisted: boolean}`.

Status: `queued | publishing | publish_acknowledged | publish_unknown | downstream_failed | downstream_persisted`. Acknowledgement is not downstream success. There is no cancellation, batch replay, retry-job mutation or audit-list endpoint.

Eligibility reasons: `event_identifier_missing`, `not_a_replayable_dlq_record`, `failure_category_not_replayable`, `event_already_persisted`, `active_replay_exists`, `source_record_expired`, `source_record_missing`, `source_record_invalid`, `tenant_signature_invalid`, `tenant_context_mismatch`, `event_identity_mismatch`, `source_event_invalid`, `source_event_not_failed`. Missing source is 404; source service/signing/database unavailable is 503. Eligible categories are database, kafka, processing; DLQ topic must match configured topic.

409 envelope is `{detail:{code:"replay_ineligible",reason}}` or `{detail:{code:"replay_conflict",message}}`. Idempotency is organization-scoped: same key + same failure reuses a job; same key + other failure conflicts. Future frontend: show evidence, get explicit confirmation, generate one key per confirmed intent, retain it for ambiguous retries, recheck eligibility, and never auto-retry a mutation with a new key.

## Other actual endpoints

| Endpoint                                                        | Auth / input                                                                                                                   | Response and notable errors                                                                                                    |
| --------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------ |
| `POST /emit`                                                    | `X-API-Key`, events:write; JSON event_type 1–100, payload object, schema_version integer >=1 default 1; extra fields forbidden | `{status:"ok",event_id,request_id}`; 401/403/422/429/503. Organization derived from key, not payload.                          |
| `POST /organizations/{organization_id}/api-keys`                | Basic + admin; JSON `{name: string(1–100)}`                                                                                    | `{api_key:string,key_id:UUID}` once, no-store; 503 on DB failure                                                               |
| `DELETE /organizations/{organization_id}/api-keys/{api_key_id}` | Basic + admin, UUID paths                                                                                                      | `{revoked:true}`; 404 key missing/already revoked, 503                                                                         |
| `POST /organizations/{organization_id}/memberships`             | Basic + admin; email 3–320 plus custom email check, role admin/operator/viewer, optional password 12–1024                      | `{user_id:UUID,role}`; password required for new user, forbidden for existing user; 422 invalid, 409 duplicate membership, 503 |
| `GET /organizations/{organization_id}/events/{event_id}`        | Basic + events:read                                                                                                            | Legacy raw event detail, no declared response model; 404/503                                                                   |
| `GET /`                                                         | Public                                                                                                                         | `{service:"event-emitter",status:"ok"}`                                                                                        |
| `GET /health`                                                   | Public                                                                                                                         | `{status:"ok"}` if signing configured; 503 otherwise; not a full dependency readiness probe                                    |

## Missing contracts / handoff to Copilot

**Do not implement these by guessing URLs in the frontend.** None of the following was found: login, logout, session/current-user, session renewal, organization/membership listing, organization creation/update, membership listing/change/removal, API-key listing. CLI bootstrap is not a web endpoint. No cookie session, browser CSRF protocol, or credentialed CORS configuration was found.

Backend engineer should provide and publish the exact contract for:

1. Session creation and invalidation, current-user/session discovery, expiry and renewal behavior; secure HttpOnly cookies, Secure in production, defined SameSite policy; no browser persistence of Basic credentials. Define CSRF and origin validation for state changes.
2. Verified active memberships with organization UUID, display name, role, user identity, expiry; unauthorized/expired/suspended/revoked behavior. Existing per-request membership checks must remain authoritative.
3. Browser transport topology: same-origin deployment or an explicit credentialed CORS allowlist; cookie scope and CSRF headers; no wildcard origin with credentials. Update existing dashboard auth dependency to accept that verified session.
4. Deploy Events feature routes and migrations; publish matching OpenAPI and confirm empty/error/oversize behaviors before enabling integration.
5. For Replay next milestone, ensure CSRF integration and no-store eligibility responses, then validate 200/202/409 and ambiguous acknowledgement flows.

Frontend integration boundary: `lib/auth/session.tsx`. Default is permanently blocked; there is no environment-variable bypass and no password form sending credentials anywhere. Replace it only after the actual backend session contract exists. `createEventsApi` accepts the verified session abstraction and validates selected membership before issuing requests; this is defense in depth, not server authorization. Query keys include user + organization and switching cancels/clears caches. No query persistence. API URL is public configuration only. `credentials:include` is preparatory cookie transport, not a workaround for HTTP Basic. Live data is **not connected** in this release.
