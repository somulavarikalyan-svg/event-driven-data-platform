import { it, expect } from "vitest";
import { readFilters, filtersToSearch, filterFormSchema } from "@/lib/filters";
it("round trips filters through URLs without losing timezone boundaries", () => {
  const f = {
    event_type: "order.created",
    created_after: "2026-01-01T00:00:00+05:30",
    created_before: "2026-02-01T00:00:00Z",
    limit: 25,
    offset: 50,
  };
  expect(readFilters(new URLSearchParams(filtersToSearch(f)))).toEqual(f);
});
it("normalizes invalid URL parameters", () => {
  expect(
    readFilters(
      new URLSearchParams(
        "limit=0&offset=-3&created_after=nonsense&event_type=%20%20",
      ),
    ),
  ).toEqual({
    limit: 50,
    offset: 0,
    event_type: undefined,
    created_after: undefined,
    created_before: undefined,
  });
});
it("rejects reversed date ranges in the form", () => {
  expect(
    filterFormSchema.safeParse({
      event_type: "",
      created_after: "2026-02-01T10:00",
      created_before: "2026-01-01T10:00",
    }).success,
  ).toBe(false);
});
