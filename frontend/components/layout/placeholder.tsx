import Link from "next/link";
import { ArrowRight, Construction } from "lucide-react";
import { PageHeader } from "./page-header";
import { Button } from "@/components/ui/button";
export function Placeholder({
  title,
  description,
}: {
  title: string;
  description: string;
}) {
  return (
    <>
      <PageHeader
        eyebrow="YOUR OPERATIONS WORKSPACE"
        title={title}
        description={description}
      />
      <section className="placeholder-card">
        <span className="notice-tag">PLANNED FEATURE</span>
        <div className="state-icon">
          <Construction />
        </div>
        <h2>This workspace is taking shape</h2>
        <p>
          {title} is not implemented in this release. Start with Events Explorer
          to inspect stored events when secure sign-in is available.
        </p>
        <Button variant="outline" asChild>
          <Link href="/events">
            Open Events Explorer
            <ArrowRight />
          </Link>
        </Button>
      </section>
    </>
  );
}
