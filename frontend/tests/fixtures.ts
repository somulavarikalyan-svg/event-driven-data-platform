// Isolated TEST FIXTURES. Never imported by production code.
import type { SessionState } from "@/lib/auth/session";
export const organizationId = "d789a8e8-7932-4c8d-b8bd-d2559d85d663";
export const otherOrganizationId = "a789a8e8-7932-4c8d-b8bd-d2559d85d663";
export const session: SessionState = {
  status: "authenticated",
  user: { id: "test-user", email: "fixture@example.test" },
  memberships: [
    { organizationId, name: "Test fixture organization", role: "viewer" },
  ],
  organizationId,
  selectOrganization: () => {},
};
export const event = {
  event_id: "fixture-event-1",
  event_type: "order.created",
  payload: {
    order_id: "fixture-order",
    nested: { amount: 12 },
    safe: "<script>alert(1)</script>",
  },
  created_at: "2026-01-01T00:00:00Z",
};
export const page = { items: [event], total_count: 1, limit: 50, offset: 0 };
