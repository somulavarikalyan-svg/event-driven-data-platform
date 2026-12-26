"use client";
import { useQuery } from "@tanstack/react-query";
import { useSession, selectedMembership } from "@/lib/auth/session";
import { createApiClient, shouldRetry } from "@/lib/api/client";
import { createEventsApi } from "@/lib/api/events";
import type { EventFilters } from "@/types/events";
function useEventsContext() {
  const session = useSession();
  return {
    session,
    member: selectedMembership(session),
    api: createEventsApi(
      createApiClient(process.env.NEXT_PUBLIC_API_BASE_URL || ""),
    ),
  };
}
export function useEvents(filters: EventFilters) {
  const { session, member, api } = useEventsContext();
  return useQuery({
    queryKey: [
      "events",
      session.status === "authenticated" ? session.user.id : null,
      member?.organizationId,
      filters,
    ],
    queryFn: ({ signal }) => api.list(session, filters, signal),
    enabled: !!member,
    retry: shouldRetry,
    retryDelay: (attempt) => Math.min(250 * 2 ** attempt, 1000),
  });
}
export function useEventSummary(filters: EventFilters) {
  const { session, member, api } = useEventsContext();
  const { event_type, created_after, created_before } = filters;
  return useQuery({
    queryKey: [
      "event-summary",
      session.status === "authenticated" ? session.user.id : null,
      member?.organizationId,
      { event_type, created_after, created_before },
    ],
    queryFn: ({ signal }) => api.summary(session, filters, signal),
    enabled: !!member,
    retry: shouldRetry,
    retryDelay: (attempt) => Math.min(250 * 2 ** attempt, 1000),
  });
}
export function useEvent(id: string | null) {
  const { session, member, api } = useEventsContext();
  return useQuery({
    queryKey: [
      "event",
      session.status === "authenticated" ? session.user.id : null,
      member?.organizationId,
      id,
    ],
    queryFn: ({ signal }) => api.detail(session, id!, signal),
    enabled: !!member && !!id,
    retry: shouldRetry,
    retryDelay: (attempt) => Math.min(250 * 2 ** attempt, 1000),
  });
}
