"use client";
import {
  useTable,
  tableFeatures,
  flexRender,
  type ColumnDef,
} from "@tanstack/react-table";
import { ArrowUpRight, Copy, Layers3 } from "lucide-react";
import { toast } from "sonner";
import type { EventRecord } from "@/types/events";
import { formatDate } from "@/lib/utils";
import { Button } from "@/components/ui/button";
export async function copyEventId(id: string) {
  try {
    await navigator.clipboard.writeText(id);
    toast.success("Event ID copied");
  } catch {
    toast.error("Could not copy. Select the event ID and copy it manually.");
  }
}
const features = tableFeatures({});
export function EventsTable({
  items,
  onSelect,
  children,
}: {
  items: EventRecord[];
  onSelect: (id: string) => void;
  children?: React.ReactNode;
}) {
  const columns: ColumnDef<typeof features, EventRecord>[] = [
    {
      accessorKey: "event_id",
      header: "Event ID",
      cell: ({ row }) => (
        <div className="flex items-center gap-2">
          <Button
            variant="ghost"
            className="event-id"
            onClick={() => onSelect(row.original.event_id)}
          >
            {row.original.event_id}
          </Button>
          <Button
            size="icon"
            variant="ghost"
            aria-label={`Copy event ID ${row.original.event_id}`}
            onClick={() => void copyEventId(row.original.event_id)}
          >
            <Copy />
          </Button>
        </div>
      ),
    },
    {
      accessorKey: "event_type",
      header: "Event type",
      cell: (cell) => (
        <span className="event-type">{cell.getValue<string>()}</span>
      ),
    },
    {
      accessorKey: "created_at",
      header: "Created at (UTC)",
      cell: (cell) => (
        <span className="whitespace-nowrap text-muted-foreground">
          {formatDate(cell.getValue<string>())}
        </span>
      ),
    },
    {
      id: "detail",
      header: () => <span className="sr-only">Details</span>,
      cell: ({ row }) => (
        <Button
          variant="ghost"
          size="icon"
          onClick={() => onSelect(row.original.event_id)}
          aria-label={`View event ${row.original.event_id}`}
        >
          <ArrowUpRight />
        </Button>
      ),
    },
  ];
  const table = useTable({ features, data: items, columns });
  return (
    <>
      <div className="table-scroll">
        <table>
          <caption className="sr-only">
            Persisted events in the selected organization, newest first
          </caption>
          <thead>
            {table.getHeaderGroups().map((group) => (
              <tr key={group.id}>
                {group.headers.map((header) => (
                  <th key={header.id} scope="col">
                    {flexRender(
                      header.column.columnDef.header,
                      header.getContext(),
                    )}
                  </th>
                ))}
              </tr>
            ))}
          </thead>
          <tbody>
            {table.getRowModel().rows.map((row) => (
              <tr key={row.id}>
                {row.getAllCells().map((cell) => (
                  <td key={cell.id}>
                    {flexRender(cell.column.columnDef.cell, cell.getContext())}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {children ||
        (items.length === 0 && (
          <div className="empty-state">
            <div className="state-icon">
              <Layers3 />
            </div>
            <h3>No events match these filters</h3>
            <p>
              Try a different event type or a wider time range. Only persisted
              events appear here.
            </p>
          </div>
        ))}
    </>
  );
}
