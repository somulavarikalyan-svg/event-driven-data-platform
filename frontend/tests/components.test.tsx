import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { it, expect, vi } from "vitest";
import { EventsTable } from "@/components/events/events-table";
import { EventFilterForm } from "@/components/events/event-filters";
import { BlockedState, ErrorState } from "@/components/ui/states";
import { event } from "./fixtures";
it("opens a record with keyboard interaction", async () => {
  const user = userEvent.setup();
  const select = vi.fn();
  render(<EventsTable items={[event]} onSelect={select} />);
  const button = screen.getByRole("button", { name: event.event_id });
  button.focus();
  await user.keyboard("{Enter}");
  expect(select).toHaveBeenCalledWith(event.event_id);
});
it("applies exact event type and resets pagination", async () => {
  const user = userEvent.setup();
  const change = vi.fn();
  render(
    <EventFilterForm filters={{ limit: 25, offset: 75 }} onChange={change} />,
  );
  await user.type(screen.getByLabelText("Event type"), "order.created");
  await user.click(screen.getByRole("button", { name: "Apply filters" }));
  await waitFor(() =>
    expect(change).toHaveBeenCalledWith({
      limit: 25,
      offset: 0,
      event_type: "order.created",
      created_after: undefined,
      created_before: undefined,
    }),
  );
});
it("distinguishes blocked access from an empty result", () => {
  const { unmount } = render(<BlockedState />);
  expect(screen.getByText("No event data has been requested")).toBeVisible();
  unmount();
  render(<EventsTable items={[]} onSelect={() => {}} />);
  expect(screen.getByText("No events match these filters")).toBeVisible();
});
it("announces errors and offers a retry", async () => {
  const retry = vi.fn();
  render(<ErrorState error={new Error("Service unavailable")} retry={retry} />);
  expect(screen.getByRole("alert")).toHaveTextContent("Service unavailable");
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(retry).toHaveBeenCalledOnce();
});
