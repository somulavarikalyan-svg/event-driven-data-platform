import Link from "next/link";
import { Activity, ArrowLeft, LockKeyhole, ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
export const metadata = { title: "Sign-in status" };
export default function SignIn() {
  return (
    <main className="auth-page">
      <div className="auth-brand">
        <Activity />
        EventOps <span>AI</span>
      </div>
      <section className="auth-card">
        <div className="state-icon">
          <LockKeyhole />
        </div>
        <div className="eyebrow">WORKSPACE ACCESS</div>
        <h1>Secure sign-in is on its way</h1>
        <p>
          Your organization’s events belong behind a secure session. Browser
          sign-in is not connected in this release.
        </p>
        <div className="auth-status">
          <ShieldCheck />
          <div>
            <strong>Waiting for workspace authentication</strong>
            <p>
              Your administrator will connect secure sign-in and organization
              access. No credentials are requested or stored here.
            </p>
          </div>
        </div>
        <Button disabled className="w-full">
          Sign-in unavailable
        </Button>
        <Button variant="ghost" asChild className="w-full">
          <Link href="/events">
            <ArrowLeft />
            Return to Events Explorer
          </Link>
        </Button>
      </section>
      <p className="auth-footnote">Event operations & incident recovery</p>
    </main>
  );
}
