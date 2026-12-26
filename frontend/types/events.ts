import { z } from "zod";
export const eventSchema = z.object({
  event_id: z.string(),
  event_type: z.string(),
  payload: z.record(z.string(), z.unknown()),
  created_at: z.iso.datetime({ offset: true }),
});
export const eventPageSchema = z.object({
  items: z.array(eventSchema),
  total_count: z.number().int().nonnegative(),
  limit: z.number().int().min(1).max(100),
  offset: z.number().int().min(0).max(10000),
});
export const eventSummarySchema = z.object({
  event_count: z.number().int().nonnegative(),
  first_created_at: z.iso.datetime({ offset: true }).nullable(),
  last_created_at: z.iso.datetime({ offset: true }).nullable(),
});
export type EventRecord = z.infer<typeof eventSchema>;
export type EventPage = z.infer<typeof eventPageSchema>;
export type EventSummary = z.infer<typeof eventSummarySchema>;
export type EventFilters = {
  event_type?: string;
  created_after?: string;
  created_before?: string;
  limit: number;
  offset: number;
};
