"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useTheme } from "next-themes";
import { useQueryClient } from "@tanstack/react-query";
import * as Dropdown from "@radix-ui/react-dropdown-menu";
import {
  Activity,
  ArrowUpRight,
  BookOpen,
  ChevronDown,
  ChevronsUpDown,
  CircleHelp,
  Command,
  Gauge,
  Layers3,
  Menu,
  Moon,
  Plug,
  RotateCcw,
  Settings2,
  ShieldCheck,
  Sparkles,
  Sun,
  TriangleAlert,
  UserRound,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { selectedMembership, useSession } from "@/lib/auth/session";
const navigation = [
  { href: "/overview", label: "Overview", icon: Gauge },
  { href: "/events", label: "Events", icon: Layers3 },
  { href: "/failures", label: "Failures", icon: TriangleAlert },
  { href: "/replay", label: "Replay", icon: RotateCcw },
  { href: "/copilot", label: "AI Copilot", icon: Sparkles },
  { href: "/knowledge-base", label: "Knowledge Base", icon: BookOpen },
  { href: "/integrations", label: "Integrations", icon: Plug },
  { href: "/settings", label: "Settings", icon: Settings2 },
];
function Brand() {
  return (
    <Link href="/events" className="brand" aria-label="EventOps AI home">
      <span className="brand-mark">
        <Activity size={21} />
      </span>
      <span>
        EventOps <span className="brand-ai">AI</span>
      </span>
    </Link>
  );
}
function Navigation({ close }: { close?: () => void }) {
  const pathname = usePathname();
  return (
    <nav aria-label="Main navigation">
      <div className="nav-label">WORKSPACE</div>
      {navigation.map(({ href, label, icon: Icon }, index) => (
        <Link
          key={href}
          href={href}
          onClick={close}
          aria-current={pathname === href ? "page" : undefined}
          className={`nav-item ${index === 4 ? "nav-separated" : ""}`}
        >
          <Icon size={18} />
          <span>{label}</span>
          {label === "AI Copilot" && <span className="soon-tag">SOON</span>}
        </Link>
      ))}
    </nav>
  );
}
export function AppShell({ children }: { children: React.ReactNode }) {
  const [mobile, setMobile] = useState(false);
  const { setTheme, resolvedTheme } = useTheme();
  const session = useSession();
  const member = selectedMembership(session);
  const memberships =
    session.status === "authenticated" ? session.memberships : [];
  const selectionInvalid = session.status === "authenticated" && !member;
  const client = useQueryClient();
  useEffect(() => {
    if (!selectionInvalid) return;
    client.clear();
  }, [client, selectionInvalid]);
  async function switchOrg(id: string) {
    if (
      session.status !== "authenticated" ||
      !session.memberships.some((m) => m.organizationId === id)
    )
      return;
    await client.cancelQueries();
    client.clear();
    session.selectOrganization(id);
  }
  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">
        Skip to content
      </a>
      <aside className="desktop-sidebar">
        <Brand />
        <Navigation />
        <div className="sidebar-bottom">
          <div className="workspace-note">
            <ShieldCheck size={19} />
            <span>
              Built for reliable operations
              <small>Your workspace. Your events.</small>
            </span>
          </div>
          <Link href="/settings" className="sidebar-help">
            <CircleHelp size={17} />
            Workspace information
            <ArrowUpRight size={14} />
          </Link>
          <div className="sidebar-version">
            <span className="version-dot" />
            EventOps AI <span>EOP-008A</span>
          </div>
        </div>
      </aside>
      <div className="workspace">
        <header className="topbar">
          <div className="flex min-w-0 items-center gap-3">
            <Dialog open={mobile} onOpenChange={setMobile}>
              <DialogTrigger asChild>
                <Button
                  variant="ghost"
                  size="icon"
                  className="lg:hidden"
                  aria-label="Open navigation"
                >
                  <Menu />
                </Button>
              </DialogTrigger>
              <DialogContent className="left-0 right-auto max-w-72 bg-[#101e2b] text-white">
                <DialogTitle className="sr-only">
                  Workspace navigation
                </DialogTitle>
                <DialogDescription className="sr-only">
                  Choose a workspace page.
                </DialogDescription>
                <Brand />
                <Navigation close={() => setMobile(false)} />
              </DialogContent>
            </Dialog>
            <span className="topbar-label hidden sm:inline">Workspace</span>
            <span className="hidden text-border sm:inline">/</span>
            <Dropdown.Root>
              <Dropdown.Trigger asChild>
                <Button
                  variant="ghost"
                  className="org-selector"
                  disabled={memberships.length === 0}
                  aria-label={
                    member?.name ||
                    (memberships.length
                      ? "Choose an organization"
                      : "No available organization")
                  }
                >
                  <span className="org-avatar">
                    <Command size={16} />
                  </span>
                  <span className="truncate">
                    {member?.name ||
                      (memberships.length
                        ? "Choose an organization"
                        : "No available organization")}
                  </span>
                  <ChevronsUpDown />
                </Button>
              </Dropdown.Trigger>
              <Dropdown.Portal>
                <Dropdown.Content className="dropdown-content" align="start">
                  {memberships.map((m) => (
                    <Dropdown.Item
                      className="dropdown-item"
                      key={m.organizationId}
                      onSelect={() => void switchOrg(m.organizationId)}
                    >
                      {m.name}
                      <span className="ml-auto text-xs text-muted-foreground">
                        {m.role}
                      </span>
                    </Dropdown.Item>
                  ))}
                </Dropdown.Content>
              </Dropdown.Portal>
            </Dropdown.Root>
            {selectionInvalid && memberships.length === 0 && (
              <span role="status" className="sr-only">
                Your organization access changed. No organizations are
                available.
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            <span className="connection-badge hidden md:inline-flex">
              <span />
              {member ? "Session connected" : "Awaiting sign-in"}
            </span>
            <Button
              size="icon"
              variant="ghost"
              onClick={() =>
                setTheme(resolvedTheme === "dark" ? "light" : "dark")
              }
              aria-label="Toggle color theme"
            >
              <Sun className="hidden dark:block" />
              <Moon className="dark:hidden" />
            </Button>
            <div className="topbar-divider" />
            <Dropdown.Root>
              <Dropdown.Trigger asChild>
                <Button variant="ghost" aria-label="Open account menu">
                  <span className="account-avatar">
                    <UserRound size={17} />
                  </span>
                  <ChevronDown />
                </Button>
              </Dropdown.Trigger>
              <Dropdown.Portal>
                <Dropdown.Content align="end" className="dropdown-content">
                  <Dropdown.Label className="p-2 text-xs text-muted-foreground">
                    {session.status === "authenticated"
                      ? session.user.email
                      : "No active session"}
                  </Dropdown.Label>
                  <Dropdown.Item asChild className="dropdown-item">
                    <Link href="/sign-in">Sign-in status</Link>
                  </Dropdown.Item>
                  <Dropdown.Item asChild className="dropdown-item">
                    <Link href="/settings">Workspace settings</Link>
                  </Dropdown.Item>
                </Dropdown.Content>
              </Dropdown.Portal>
            </Dropdown.Root>
          </div>
        </header>
        <main id="main-content" tabIndex={-1}>
          {children}
        </main>
        <footer className="workspace-footer">
          <span>EventOps AI · Event operations & recovery</span>
          <span>Workspace access is verified by the server</span>
        </footer>
      </div>
    </div>
  );
}
