import { z } from "zod";
import type { EventFilters } from "@/types/events";
export const filterFormSchema = z
  .object({
    event_type: z.string().max(100),
    created_after: z.string(),
    created_before: z.string(),
  })
  .superRefine((v, ctx) => {
    for (const key of ["created_after", "created_before"] as const)
      if (v[key] && !Number.isFinite(Date.parse(v[key])))
        ctx.addIssue({
          code: "custom",
          path: [key],
          message: "Enter a valid date and time.",
        });
    if (
      v.created_after &&
      v.created_before &&
      Date.parse(v.created_after) > Date.parse(v.created_before)
    )
      ctx.addIssue({
        code: "custom",
        path: ["created_before"],
        message: "End must be on or after start.",
      });
  });
export type FilterForm = z.infer<typeof filterFormSchema>;
export function readFilters(
  params: Pick<URLSearchParams, "get">,
): EventFilters {
  const number = (key: string, fallback: number, min: number, max: number) => {
    const raw = params.get(key);
    const n = raw === null ? fallback : Number(raw);
    return Number.isInteger(n) && n >= min && n <= max ? n : fallback;
  };
  const timestamp = (key: string) => {
    const raw = params.get(key);
    return raw && z.iso.datetime({ offset: true }).safeParse(raw).success
      ? raw
      : undefined;
  };
  const type = params.get("event_type") || "";
  const after = timestamp("created_after");
  const before = timestamp("created_before");
  return {
    event_type: type.trim() && type.length <= 100 ? type : undefined,
    created_after: after,
    created_before:
      after && before && Date.parse(after) > Date.parse(before)
        ? undefined
        : before,
    limit: number("limit", 50, 1, 100),
    offset: number("offset", 0, 0, 10000),
  };
}
export function filtersToSearch(filters: EventFilters) {
  const p = new URLSearchParams();
  for (const [key, value] of Object.entries(filters))
    if (value !== undefined && value !== "") p.set(key, String(value));
  return p.toString();
}
export function localDateInput(value?: string) {
  if (!value) return "";
  const date = new Date(value);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 16);
}
