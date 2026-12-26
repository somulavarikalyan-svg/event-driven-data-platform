"use client";
import { ErrorState } from "@/components/ui/states";
export default function ErrorBoundary({
  reset,
}: {
  error: Error;
  reset: () => void;
}) {
  return (
    <ErrorState
      error={new Error("This page could not be displayed. Please try again.")}
      retry={reset}
    />
  );
}
