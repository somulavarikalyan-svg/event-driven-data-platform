import Link from "next/link";
export default function NotFound() {
  return (
    <main className="empty-state min-h-screen">
      <h1>Page not found</h1>
      <p>This page is not part of your workspace.</p>
      <Link className="text-primary underline" href="/events">
        Return to Events
      </Link>
    </main>
  );
}
