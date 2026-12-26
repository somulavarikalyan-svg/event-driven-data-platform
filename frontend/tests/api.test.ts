import { describe, it, expect, vi } from "vitest";
import { createApiClient, ApiError, shouldRetry } from "@/lib/api/client";
import { createEventsApi, eventParams } from "@/lib/api/events";
import { eventPageSchema } from "@/types/events";
import { organizationId, otherOrganizationId, session, page } from "./fixtures";
const filters = { limit: 50, offset: 0 };
describe("verified event contracts", () => {
  it("uses exact backend filters and omits pagination from summary", () => {
    const result = eventParams(organizationId, {
      ...filters,
      event_type: "order.created",
      created_after: "2026-01-01T00:00:00Z",
    });
    expect(result.get("organization_id")).toBe(organizationId);
    expect(result.get("event_type")).toBe("order.created");
    expect(result.get("limit")).toBe("50");
    expect(eventParams(organizationId, filters, false).has("limit")).toBe(
      false,
    );
  });
  it.each([
    { limit: 101, offset: 0 },
    { limit: 50, offset: 10001 },
    { limit: 50, offset: -1 },
    { ...filters, created_after: "2026-01-01T00:00:00" },
    {
      ...filters,
      created_after: "2026-02-01T00:00:00Z",
      created_before: "2026-01-01T00:00:00Z",
    },
  ])("rejects invalid parameters %#", (bad) => {
    expect(() => eventParams(organizationId, bad)).toThrow();
  });
  it("refuses blocked or unverified organization access before fetch", () => {
    const transport = vi.fn();
    const api = createEventsApi(
      createApiClient("https://api.example.test", transport),
    );
    expect(() => api.list({ status: "blocked" }, filters)).toThrow(
      "Secure sign-in",
    );
    expect(() =>
      api.list(
        { ...session, organizationId: otherOrganizationId } as typeof session,
        filters,
      ),
    ).toThrow("Secure sign-in");
    expect(transport).not.toHaveBeenCalled();
  });
  it("uses cookies, no credential header, no-store, and actual schema", async () => {
    const transport = vi
      .fn()
      .mockResolvedValue(new Response(JSON.stringify(page)));
    const api = createEventsApi(
      createApiClient("https://api.example.test", transport),
    );
    expect(await api.list(session, filters)).toEqual(page);
    const [url, init] = transport.mock.calls[0];
    expect(url.pathname).toBe("/api/v1/events");
    expect(url.searchParams.get("organization_id")).toBe(organizationId);
    expect(init.credentials).toBe("include");
    expect(init.cache).toBe("no-store");
    expect(init.headers).toEqual({ Accept: "application/json" });
  });
  it("escapes event identifiers in detail paths", async () => {
    const transport = vi
      .fn()
      .mockResolvedValue(new Response(JSON.stringify(page.items[0])));
    await createEventsApi(
      createApiClient("https://api.example.test", transport),
    ).detail(session, "a/b?c");
    expect(transport.mock.calls[0][0].pathname).toBe(
      "/api/v1/events/a%2Fb%3Fc",
    );
  });
  it.each([401, 403, 404, 413, 422, 429, 503])(
    "handles HTTP %i without exposing server text",
    async (status) => {
      const transport = vi.fn().mockResolvedValue(
        new Response('{"detail":"private backend text"}', {
          status,
          headers: { "X-Request-ID": "test-request" },
        }),
      );
      const request = createApiClient("https://api.example.test", transport);
      try {
        await request("/api/v1/events", new URLSearchParams(), eventPageSchema);
        throw new Error("Expected rejection");
      } catch (error) {
        expect(error).toBeInstanceOf(ApiError);
        expect(error).toMatchObject({ status, requestId: "test-request" });
        expect((error as Error).message).not.toContain("private backend text");
      }
    },
  );
  it("rejects malformed successful responses", async () => {
    const transport = vi.fn().mockResolvedValue(new Response('{"items":[]}'));
    await expect(
      createApiClient("https://api.example.test", transport)(
        "/api/v1/events",
        new URLSearchParams(),
        eventPageSchema,
      ),
    ).rejects.toThrow("unexpected response");
  });
  it("times out a stalled request", async () => {
    const transport = vi.fn(
      (_url, init) =>
        new Promise<Response>((_resolve, reject) =>
          init?.signal?.addEventListener("abort", () =>
            reject(new Error("abort")),
          ),
        ),
    );
    await expect(
      createApiClient("https://api.example.test", transport, 5)(
        "/api/v1/events",
        new URLSearchParams(),
        eventPageSchema,
      ),
    ).rejects.toMatchObject({ status: 408 });
  });
  it("does not retry authorization or validation failures", () => {
    for (const status of [401, 403, 404, 413, 422, 429])
      expect(shouldRetry(0, new ApiError(status, "error"))).toBe(false);
    expect(shouldRetry(0, new ApiError(503, "error"))).toBe(true);
    expect(shouldRetry(1, new ApiError(503, "error"))).toBe(false);
  });
});
