"use client";
import { useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  ArrowDownWideNarrow,
  ArrowLeft,
  ArrowRight,
  Database,
  Info,
  RefreshCw,
} from "lucide-react";
import { PageHeader } from "@/components/layout/page-header";
import { Button } from "@/components/ui/button";
import { BlockedState, ErrorState, LoadingState } from "@/components/ui/states";
import { useSession, selectedMembership } from "@/lib/auth/session";
import { useEvents, useEventSummary } from "@/hooks/use-events";
import { readFilters, filtersToSearch } from "@/lib/filters";
import { formatDate } from "@/lib/utils";
import { EventFilterForm } from "./event-filters";
import { EventsTable } from "./events-table";
import { EventDetail } from "./event-detail";
import type { EventFilters } from "@/types/events";
export function EventsExplorer() {
  const params = useSearchParams();
  const router = useRouter();
  const filters = readFilters(params);
  const session = useSession();
  const member = selectedMembership(session);
  const query = useEvents(filters);
  const summary = useEventSummary(filters);
  const [selected, setSelected] = useState<{ org: string; id: string } | null>(
    null,
  );
  const ready = !!member;
  const data = ready && !query.error ? query.data : undefined;
  const total = data?.total_count;
  function update(next: EventFilters) {
    router.push(`/events?${filtersToSearch(next)}`, { scroll: false });
  }
  function refresh() {
    void query.refetch();
    void summary.refetch();
  }
  return (
    <>
      <PageHeader
        eyebrow="OBSERVE & INVESTIGATE"
        title="Events Explorer"
        description="Find the event. Understand the payload. Follow the evidence."
        action={
          <Button
            variant="outline"
            disabled={!ready || query.isFetching}
            onClick={refresh}
          >
            <RefreshCw className={query.isFetching ? "animate-spin" : ""} />
            Refresh
          </Button>
        }
      />
      {!ready && (
        <div className="notice">
          <Info size={18} />
          <div>
            <strong>Your workspace is waiting for a secure connection</strong>
            <p>
              You can explore the interface. Event data stays unavailable until
              secure sign-in is connected.
            </p>
          </div>
          <span className="notice-tag">SETUP REQUIRED</span>
        </div>
      )}
      <div className="event-summary">
        <div className="summary-icon">
          <Database size={20} />
        </div>
        <div>
          <span className="summary-label">Persisted events</span>
          <div className="summary-value">
            {ready && !summary.error && summary.data
              ? summary.data.event_count.toLocaleString()
              : "—"}
            <span>
              {!ready
                ? "Awaiting workspace access"
                : summary.isError
                  ? "Summary unavailable"
                  : summary.isPending
                    ? "Loading summary…"
                    : "matching current filters"}
            </span>
          </div>
        </div>
        <div className="summary-range">
          <span className="summary-label">Latest event</span>
          <div>
            {ready && !summary.error && summary.data
              ? formatDate(summary.data.last_created_at)
              : "—"}
          </div>
        </div>
      </div>
      <section className="events-card" aria-label="Event search and results">
        <EventFilterForm
          key={filtersToSearch(filters)}
          filters={filters}
          onChange={update}
        />
        <div className="table-toolbar">
          <div className="flex items-center gap-2">
            <h2>Event records</h2>
            {total !== undefined && (
              <span className="count-tag">{total.toLocaleString()}</span>
            )}
          </div>
          <span>
            <ArrowDownWideNarrow size={14} />
            Newest first
          </span>
        </div>
        <EventsTable
          items={data?.items || []}
          onSelect={(id) => {
            if (member) setSelected({ org: member.organizationId, id });
          }}
        >
          {!ready ? (
            <BlockedState />
          ) : query.isPending ? (
            <LoadingState />
          ) : query.error ? (
            <ErrorState error={query.error} retry={refresh} />
          ) : undefined}
        </EventsTable>
        <div className="pagination">
          <span role="status" aria-label="Event pagination status">
            {!ready
              ? "Connect a workspace to view events"
              : query.isPending
                ? "Loading event results…"
                : query.error
                  ? "Event results unavailable"
                  : total === 0
                    ? "0 events"
                    : data?.items.length && total !== undefined
                      ? `${filters.offset + 1}–${filters.offset + data.items.length} of ${total.toLocaleString()} events`
                      : "No events on this page"}
          </span>
          <div className="flex flex-wrap items-center gap-3">
            <label htmlFor="page-size">Rows per page</label>
            <select
              id="page-size"
              value={filters.limit}
              onChange={(e) =>
                update({ ...filters, limit: Number(e.target.value), offset: 0 })
              }
            >
              {Array.from(new Set([25, 50, 100, filters.limit]))
                .sort((a, b) => a - b)
                .map((n) => (
                  <option key={n} value={n}>
                    {n}
                  </option>
                ))}
            </select>
            <Button
              variant="outline"
              size="icon"
              aria-label="Previous page"
              disabled={!ready || filters.offset === 0 || query.isFetching}
              onClick={() =>
                update({
                  ...filters,
                  offset: Math.max(0, filters.offset - filters.limit),
                })
              }
            >
              <ArrowLeft />
            </Button>
            <Button
              variant="outline"
              size="icon"
              aria-label="Next page"
              disabled={
                !ready ||
                total === undefined ||
                filters.offset + filters.limit >= total ||
                filters.offset + filters.limit > 10000 ||
                query.isFetching
              }
              onClick={() =>
                update({ ...filters, offset: filters.offset + filters.limit })
              }
            >
              <ArrowRight />
            </Button>
          </div>
        </div>
        {filters.offset + filters.limit > 10000 && (
          <p className="px-5 pb-4 text-xs text-muted-foreground">
            Pagination ends at offset 10,000. Narrow the date range to explore
            more events.
          </p>
        )}
      </section>
      <div className="explorer-note">
        <Info size={15} />
        <span>
          Events are records persisted by your workers. An event’s presence here
          is not a processing-status report.
        </span>
      </div>
      <EventDetail
        id={
          selected?.org === member?.organizationId ? selected?.id || null : null
        }
        onClose={() => setSelected(null)}
      />
    </>
  );
}
