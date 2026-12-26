# EventOps AI frontend — EOP-008A

## Run locally

From `/Users/pavankalyan/projects/event-driven-data-platform-frontend/frontend`:

```sh
npm ci
npm run dev
```

Open http://127.0.0.1:3002/events. Production: `npm run build` followed by `npm start`. Node 26.15.1 / npm 11.21.3 were used for verification. Dependencies are pinned in package.json and package-lock.json. No external fonts or image downloads are needed at runtime.

Only frontend files have been added. Do not start the backend from this worktree: its clean baseline does not include Copilot's uncommitted feature changes.

## Implemented

- Next.js App Router, TypeScript, React, Tailwind v4, shadcn-style owned Radix button/dialog components, Lucide, TanStack Query and Table v9, React Hook Form + Zod, Sonner and next-themes.
- Responsive sidebar/mobile navigation dialog, account menu, verified-membership organization selector abstraction, light/dark themes, page headers, loading and error boundaries, toast feedback.
- Events Explorer: exact event-type and local datetime inputs (converted to timezone-bearing ISO), URL-synchronized filters, server pagination and offset cap, rows/page control, detail drawer, escaped JSON viewer, copy ID, summary totals/latest event from the actual contract, no made-up event status.
- Secure sign-in status screen. It requests no credentials and makes no login calls.
- Overview, Failures, Replay, AI Copilot, Knowledge Base, Integrations and Settings are explicitly labeled planned-feature pages.
- Typed API adapter, Zod runtime response checks, sanitized errors, request ID retention, 12-second timeout, cancellation and one retry only for transient read failures. Query caches are not persisted. User and organization are included in query keys.
- Recharts is installed for future verified time-series endpoints; this release deliberately has no fabricated chart.

## Integration is blocked, by design

No screen is connected to live authenticated data. Source investigation found Basic auth only, and the running API OpenAPI does not yet have the feature routes. `SessionContext` defaults to `blocked`; there is no public bypass, fixture route, login endpoint guess or credentials-in-storage workaround. URL configuration alone cannot unlock requests.

`NEXT_PUBLIC_API_BASE_URL` may contain only a public API origin (see `.env.example`). The typed adapter targets the verified feature-source endpoints, uses cookies in preparation for the future browser contract, and checks that the selected organization is in verified session memberships. Those client checks never replace backend authorization. See [BACKEND-CONTRACTS.md](BACKEND-CONTRACTS.md) for source provenance, request/response schemas, RBAC, pagination, errors, deployment mismatch and the concrete handoff to Copilot.

After backend sessions are implemented: add a provider using only the published session/current-user and membership contracts; validate the response; cancel and clear queries on session expiry/logout/user or membership changes; preserve the selector's cache clearing; verify CSRF and cookie/CORS behavior with the backend. Add real auth/session end-to-end tests before release. Do not simply set an authenticated context from browser input.

## Validation

```sh
npm run typecheck
npm run lint
npm test
npm run build
npm run test:browser-install
npm run test:e2e
npm run format:check
```

The browser installer stores Chromium under frontend/node_modules (`PLAYWRIGHT_BROWSERS_PATH=0`). Browser tests start only the frontend production server at port 3002 and stop it afterward. They do not touch Kafka/Postgres or call protected APIs. Test fixtures live only under `tests/` and are never imported by the application. API and query tests use injected transports/isolated mocked fetch with an explicitly test-only session.

## Next milestone

EOP-008B: Failures and Replay. First resolve secure sessions and deploy the feature API. Then add failure filters/history/detail, persisted evidence, eligibility explanations, explicit replay confirmation, stable idempotency keys per intent, 200/202/409 handling, and job polling that distinguishes broker acknowledgement from downstream persistence.

## Framework references

- [Next.js installation](https://nextjs.org/docs/app/getting-started/installation)
- [shadcn Tailwind v4](https://ui.shadcn.com/docs/tailwind-v4)
- [TanStack Table v9 features](https://tanstack.com/table/latest/docs/guide/features)
