import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { it, expect, vi } from "vitest";
import { useEvents } from "@/hooks/use-events";
import { AppShell } from "@/components/layout/app-shell";
import { ThemeProvider } from "next-themes";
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

it("blocks requests and recovers to a still-valid membership after access changes", async () => {
  const user = userEvent.setup();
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
  const selectOrganization = vi.fn();
  const client = new QueryClient({
    defaultOptions: { queries: { gcTime: 0, retry: false } },
  });
  function tree(state: SessionState) {
    return (
      <ThemeProvider attribute="class">
        <QueryClientProvider client={client}>
          <SessionContext.Provider value={state}>
            <AppShell>
              <Probe />
            </AppShell>
          </SessionContext.Provider>
        </QueryClientProvider>
      </ThemeProvider>
    );
  }
  const { rerender } = render(tree(session));
  await screen.findByText(organizationId);
  const changed: SessionState = {
    status: "authenticated",
    user:
      session.status === "authenticated" ? session.user : { id: "", email: "" },
    organizationId,
    memberships: [
      {
        organizationId: otherOrganizationId,
        name: "Still authorized",
        role: "viewer",
      },
    ],
    selectOrganization,
  };
  rerender(tree(changed));
  expect(screen.queryByText(organizationId)).not.toBeInTheDocument();
  expect(
    screen.getByRole("button", { name: "Choose an organization" }),
  ).toBeEnabled();
  await user.click(
    screen.getByRole("button", { name: "Choose an organization" }),
  );
  await user.click(screen.getByRole("menuitem", { name: /Still authorized/ }));
  expect(selectOrganization).toHaveBeenCalledWith(otherOrganizationId);
  expect(fetcher).toHaveBeenCalledTimes(1);
  const selectedOther: SessionState = {
    ...changed,
    organizationId: otherOrganizationId,
  };
  rerender(tree(selectedOther));
  await screen.findByText(otherOrganizationId);
  expect(fetcher).toHaveBeenCalledTimes(2);
  const none: SessionState = {
    ...selectedOther,
    memberships: [],
    selectOrganization: vi.fn(),
  };
  rerender(tree(none));
  expect(screen.getByRole("status")).toHaveTextContent(
    "No organizations are available",
  );
  expect(
    screen.getByRole("button", { name: "No available organization" }),
  ).toBeDisabled();
  expect(fetcher).toHaveBeenCalledTimes(2);
});
