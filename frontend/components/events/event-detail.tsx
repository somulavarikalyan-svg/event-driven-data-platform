"use client";
import { Braces, Copy } from "lucide-react";
import {
  Dialog,
  DialogContent,
  DialogTitle,
  DialogDescription,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { ErrorState, LoadingState } from "@/components/ui/states";
import { useEvent } from "@/hooks/use-events";
import { formatDate } from "@/lib/utils";
import { copyEventId } from "./events-table";
export function EventDetail({
  id,
  onClose,
}: {
  id: string | null;
  onClose: () => void;
}) {
  const query = useEvent(id);
  return (
    <Dialog
      open={!!id}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <DialogContent>
        <div className="eyebrow">EVENT EXPLORER</div>
        <DialogTitle className="mt-2 text-2xl font-semibold">
          Event details
        </DialogTitle>
        <DialogDescription className="mt-2 text-sm text-muted-foreground">
          The stored event record and its original JSON payload.
        </DialogDescription>
        {query.isPending ? (
          <LoadingState />
        ) : query.error ? (
          <ErrorState error={query.error} retry={() => void query.refetch()} />
        ) : (
          query.data && (
            <>
              <dl className="detail-fields">
                <dt>Event ID</dt>
                <dd className="flex items-start gap-2">
                  <code className="min-w-0 break-all">
                    {query.data.event_id}
                  </code>
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label="Copy event ID"
                    onClick={() => void copyEventId(query.data.event_id)}
                  >
                    <Copy />
                  </Button>
                </dd>
                <dt>Event type</dt>
                <dd>
                  <span className="event-type">{query.data.event_type}</span>
                </dd>
                <dt>Created at</dt>
                <dd>{formatDate(query.data.created_at)}</dd>
              </dl>
              <div className="payload-heading">
                <Braces size={17} />
                <h3>Payload</h3>
                <span className="ml-auto text-xs text-muted-foreground">
                  JSON · read only
                </span>
              </div>
              <pre
                className="json-viewer"
                tabIndex={0}
                aria-label="Event JSON payload"
              >
                {JSON.stringify(query.data.payload, null, 2)}
              </pre>
            </>
          )
        )}
      </DialogContent>
    </Dialog>
  );
}
