import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { it, expect, vi } from "vitest";
import { EventsExplorer } from "@/components/events/events-explorer";
import { SessionContext, type SessionState } from "@/lib/auth/session";
import { session, event, page } from "./fixtures";
const { push } = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push }),
  useSearchParams: () => new URLSearchParams(),
}));
function mount(state: SessionState) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  return render(
    <QueryClientProvider client={client}>
      <SessionContext.Provider value={state}>
        <EventsExplorer />
      </SessionContext.Provider>
    </QueryClientProvider>,
  );
}
it("makes no API requests without an authenticated session", async () => {
  const fetcher = vi.fn();
  vi.stubGlobal("fetch", fetcher);
  mount({ status: "blocked" });
  expect(screen.getByText("Connect your workspace")).toBeVisible();
  expect(screen.getByRole("button", { name: "Next page" })).toBeDisabled();
  expect(fetcher).not.toHaveBeenCalled();
});
it("renders data and payload using only isolated test responses", async () => {
  const user = userEvent.setup();
  vi.stubGlobal(
    "fetch",
    vi.fn(
      async (url: URL) =>
        new Response(
          JSON.stringify(
            url.pathname.endsWith("/summary")
              ? {
                  event_count: 70,
                  first_created_at: event.created_at,
                  last_created_at: event.created_at,
                }
              : url.pathname.endsWith(event.event_id)
                ? event
                : { ...page, total_count: 70 },
          ),
        ),
    ),
  );
  mount(session);
  await screen.findByRole("button", { name: event.event_id });
  await user.click(screen.getByRole("button", { name: "Next page" }));
  expect(push).toHaveBeenCalledWith("/events?limit=50&offset=50", {
    scroll: false,
  });
  await user.click(screen.getByRole("button", { name: event.event_id }));
  await waitFor(() =>
    expect(screen.getByLabelText("Event JSON payload")).toHaveTextContent(
      "fixture-order",
    ),
  );
  expect(screen.getByLabelText("Event JSON payload")).toHaveTextContent(
    "<script>alert(1)</script>",
  );
  await user.keyboard("{Escape}");
  await waitFor(() =>
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
  );
});

it("shows server authorization errors without claiming an empty result", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response("{}", { status: 403 })),
  );
  mount(session);
  await screen.findByRole("alert");
  expect(screen.getByRole("alert")).toHaveTextContent(
    "You do not have permission",
  );
  expect(
    screen.queryByText("No events match these filters"),
  ).not.toBeInTheDocument();
});
