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

it("shows a loading pagination status without a total", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(() => new Promise<Response>(() => {})),
  );
  mount(session);
  expect(
    await screen.findByRole("status", { name: "Event pagination status" }),
  ).toHaveTextContent("Loading event results");
  expect(
    screen.queryByText(/No workspace connected|of [0-9,]+ events/),
  ).not.toBeInTheDocument();
});
function summaryResponse() {
  return new Response(
    JSON.stringify({
      event_count: 0,
      first_created_at: null,
      last_created_at: null,
    }),
  );
}
function listResponse(status: number) {
  return new Response(status === 200 ? JSON.stringify(page) : "{}", { status });
}
it("recovers from HTTP 503 after a successful manual retry", async () => {
  const listFetch = vi
    .fn()
    .mockResolvedValueOnce(listResponse(503))
    .mockResolvedValueOnce(listResponse(503))
    .mockResolvedValueOnce(listResponse(200));
  const summaryFetch = vi.fn(async (input: URL): Promise<Response> => {
    expect(input.pathname).toBe("/api/v1/events/summary");
    return summaryResponse();
  });
  vi.stubGlobal(
    "fetch",
    vi.fn((input: URL) =>
      input.pathname === "/api/v1/events/summary"
        ? summaryFetch(input)
        : listFetch(input),
    ),
  );
  mount(session);
  await waitFor(() =>
    expect(
      screen.getByRole("status", { name: "Event pagination status" }),
    ).toHaveTextContent("Event results unavailable"),
  );
  expect(listFetch).toHaveBeenCalledTimes(2);
  expect(summaryFetch).toHaveBeenCalledTimes(1);
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(
    await screen.findByRole("button", { name: event.event_id }),
  ).toBeVisible();
  expect(
    screen.getByRole("status", { name: "Event pagination status" }),
  ).toHaveTextContent("1–1 of 1 events");
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(listFetch).toHaveBeenCalledTimes(3);
});
it("shows a meaningful network failure", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => {
      throw new TypeError("offline");
    }),
  );
  mount(session);
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Unable to reach the event service",
  );
});
it("shows an unavailable pagination status after list errors without stale totals", async () => {
  const listFetch = vi.fn(async (input: URL): Promise<Response> => {
    expect(input.pathname).toBe("/api/v1/events");
    return listResponse(503);
  });
  const summaryFetch = vi.fn(async (input: URL): Promise<Response> => {
    expect(input.pathname).toBe("/api/v1/events/summary");
    return summaryResponse();
  });
  vi.stubGlobal(
    "fetch",
    vi.fn((input: URL) =>
      input.pathname === "/api/v1/events/summary"
        ? summaryFetch(input)
        : listFetch(input),
    ),
  );
  mount(session);
  await waitFor(() =>
    expect(
      screen.getByRole("status", { name: "Event pagination status" }),
    ).toHaveTextContent("Event results unavailable"),
  );
  expect(screen.getByRole("alert")).toHaveTextContent(
    "temporarily unavailable",
  );
  expect(screen.queryByText(/of [0-9,]+ events/)).not.toBeInTheDocument();
  expect(listFetch).toHaveBeenCalledTimes(2);
  expect(summaryFetch).toHaveBeenCalledTimes(1);
});
