import { render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { it, expect, vi } from "vitest";
import { useEvents } from "@/hooks/use-events";
import { SessionContext, type SessionState } from "@/lib/auth/session";
import { session, page, organizationId, otherOrganizationId } from "./fixtures";
function Probe() {
  const q = useEvents({ limit: 50, offset: 0 });
  return <div>{q.data?.items[0]?.event_id || "No record"}</div>;
}
it("never reuses records across organization changes or logout", async () => {
  const fetcher = vi.fn(
    async (url: URL) =>
      new Response(
        JSON.stringify({
          ...page,
          items: [
            {
              ...page.items[0],
              event_id: url.searchParams.get("organization_id"),
            },
          ],
        }),
      ),
  );
  vi.stubGlobal("fetch", fetcher);
  const client = new QueryClient({
    defaultOptions: { queries: { gcTime: 0, retry: false } },
  });
  function tree(state: SessionState) {
    return (
      <QueryClientProvider client={client}>
        <SessionContext.Provider value={state}>
          <Probe />
        </SessionContext.Provider>
      </QueryClientProvider>
    );
  }
  const { rerender } = render(tree(session));
  await screen.findByText(organizationId);
  rerender(
    tree({
      status: "authenticated",
      user: { id: "test-user", email: "fixture@example.test" },
      organizationId: otherOrganizationId,
      memberships: [
        {
          organizationId: otherOrganizationId,
          name: "Other test fixture",
          role: "viewer",
        },
      ],
      selectOrganization: () => {},
    }),
  );
  expect(screen.queryByText(organizationId)).not.toBeInTheDocument();
  await screen.findByText(otherOrganizationId);
  rerender(tree({ status: "blocked" }));
  expect(screen.queryByText(otherOrganizationId)).not.toBeInTheDocument();
  await waitFor(() =>
    expect(
      client
        .getQueryCache()
        .getAll()
        .filter((q) => q.state.data),
    ).toHaveLength(0),
  );
  expect(fetcher).toHaveBeenCalledTimes(2);
});
