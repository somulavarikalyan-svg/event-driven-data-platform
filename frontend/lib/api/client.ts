import type { z } from "zod";
export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public requestId?: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}
const messages: Record<number, string> = {
  401: "Your session has expired. Sign in again to continue.",
  403: "You do not have permission to view this data.",
  404: "This resource is unavailable in your organization.",
  413: "The response is too large. Reduce the page size or narrow your filters.",
  422: "Check your filters and date range.",
  429: "Too many requests. Wait a moment and try again.",
  503: "The event service is temporarily unavailable. Please try again.",
};
export type Transport = (
  input: RequestInfo | URL,
  init?: RequestInit,
) => Promise<Response>;
export function createApiClient(
  baseUrl: string,
  transport: Transport = fetch,
  timeoutMs = 12000,
) {
  return async function request<T>(
    path: string,
    params: URLSearchParams,
    schema: z.ZodType<T>,
    signal?: AbortSignal,
  ): Promise<T> {
    const base = new URL(
      baseUrl ||
        (typeof window !== "undefined"
          ? window.location.origin
          : "http://localhost"),
    );
    if (
      base.username ||
      base.password ||
      !["http:", "https:"].includes(base.protocol)
    )
      throw new ApiError(0, "Invalid API URL configuration.");
    const url = new URL(path, base);
    url.search = params.toString();
    const timeout = new AbortController();
    const timer = setTimeout(() => timeout.abort(), timeoutMs);
    try {
      const response = await transport(url, {
        method: "GET",
        credentials: "include",
        cache: "no-store",
        headers: { Accept: "application/json" },
        signal: signal
          ? AbortSignal.any([signal, timeout.signal])
          : timeout.signal,
      });
      if (!response.ok)
        throw new ApiError(
          response.status,
          messages[response.status] || "The request could not be completed.",
          response.headers.get("X-Request-ID") || undefined,
        );
      const parsed = schema.safeParse(await response.json());
      if (!parsed.success)
        throw new ApiError(
          0,
          "The service returned an unexpected response. Please try again or contact your administrator.",
        );
      return parsed.data;
    } catch (error) {
      if (error instanceof ApiError) throw error;
      if (signal?.aborted) throw error;
      if (timeout.signal.aborted)
        throw new ApiError(408, "The request timed out. Please try again.");
      throw new ApiError(
        0,
        "Unable to reach the event service. Check your connection and try again.",
      );
    } finally {
      clearTimeout(timer);
    }
  };
}
export function shouldRetry(attempt: number, error: Error) {
  return (
    attempt < 1 &&
    error instanceof ApiError &&
    [0, 408, 502, 503, 504].includes(error.status)
  );
}
