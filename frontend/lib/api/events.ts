import { z } from "zod";
import { createApiClient, ApiError } from "./client";
import {
  eventSchema,
  eventPageSchema,
  eventSummarySchema,
  type EventFilters,
} from "@/types/events";
import { selectedMembership, type SessionState } from "@/lib/auth/session";
export function eventParams(
  organizationId: string,
  filters: EventFilters,
  paginated = true,
) {
  z.uuid().parse(organizationId);
  z.number().int().min(1).max(100).parse(filters.limit);
  z.number().int().min(0).max(10000).parse(filters.offset);
  const params = new URLSearchParams({ organization_id: organizationId });
  if (filters.event_type)
    params.set(
      "event_type",
      z
        .string()
        .min(1)
        .max(100)
        .refine((v) => !!v.trim())
        .parse(filters.event_type),
    );
  for (const key of ["created_after", "created_before"] as const)
    if (filters[key])
      params.set(key, z.iso.datetime({ offset: true }).parse(filters[key]));
  if (
    filters.created_after &&
    filters.created_before &&
    Date.parse(filters.created_after) > Date.parse(filters.created_before)
  )
    throw new ApiError(422, "Start must not be after end.");
  if (paginated) {
    params.set("limit", String(filters.limit));
    params.set("offset", String(filters.offset));
  }
  return params;
}
export function createEventsApi(request: ReturnType<typeof createApiClient>) {
  function scope(session: SessionState) {
    const member = selectedMembership(session);
    if (!member)
      throw new ApiError(
        401,
        "Secure sign-in is required before requesting events.",
      );
    return member.organizationId;
  }
  return {
    list: (
      session: SessionState,
      filters: EventFilters,
      signal?: AbortSignal,
    ) =>
      request(
        "/api/v1/events",
        eventParams(scope(session), filters),
        eventPageSchema,
        signal,
      ),
    summary: (
      session: SessionState,
      filters: EventFilters,
      signal?: AbortSignal,
    ) =>
      request(
        "/api/v1/events/summary",
        eventParams(scope(session), filters, false),
        eventSummarySchema,
        signal,
      ),
    detail: (session: SessionState, id: string, signal?: AbortSignal) => {
      z.string()
        .min(1)
        .max(512)
        .refine((v) => !!v.trim())
        .parse(id);
      return request(
        `/api/v1/events/${encodeURIComponent(id)}`,
        new URLSearchParams({ organization_id: scope(session) }),
        eventSchema,
        signal,
      );
    },
  };
}
