import { Suspense } from "react";
import { EventsExplorer } from "@/components/events/events-explorer";
import { LoadingState } from "@/components/ui/states";
export const metadata = { title: "Events" };
export default function EventsPage() {
  return (
    <Suspense fallback={<LoadingState />}>
      <EventsExplorer />
    </Suspense>
  );
}
