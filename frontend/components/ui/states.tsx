import { AlertCircle, LoaderCircle, LockKeyhole } from "lucide-react";
import Link from "next/link";
import { Button } from "./button";
import { sessionBlocker } from "@/lib/auth/session";
export function BlockedState() {
  return (
    <div className="empty-state">
      <div className="state-icon">
        <LockKeyhole />
      </div>
      <h3>Connect your workspace</h3>
      <p>{sessionBlocker}</p>
      <Button asChild variant="outline">
        <Link href="/sign-in">View sign-in status</Link>
      </Button>
      <span className="text-xs text-muted-foreground">
        No event data has been requested
      </span>
    </div>
  );
}
export function ErrorState({
  error,
  retry,
}: {
  error: Error;
  retry: () => void;
}) {
  return (
    <div role="alert" className="empty-state">
      <AlertCircle className="size-7 text-destructive" />
      <h3>Unable to load events</h3>
      <p>{error.message}</p>
      <Button variant="outline" onClick={retry}>
        Try again
      </Button>
    </div>
  );
}
export function LoadingState() {
  return (
    <div role="status" className="empty-state">
      <LoaderCircle className="size-6 animate-spin" />
      <p>Loading your workspace…</p>
    </div>
  );
}
