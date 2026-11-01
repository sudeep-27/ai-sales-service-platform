"use client";

import { useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { Menu, X } from "lucide-react";

import { SearchInput } from "@/components/data/search-input";
import { NotificationsBell } from "@/features/notifications/notifications-bell";
import { NotificationsProvider } from "@/features/notifications/notifications-store";
import { useSession } from "@/features/session/session-provider";
import { can } from "@/features/session/roles";

import { SidebarContent } from "./sidebar";

export function AppShell({ children }: { children: React.ReactNode }) {
  const [drawerOpen, setDrawerOpen] = useState(false);
  const pathname = usePathname();

  // Close the mobile drawer with Escape.
  useEffect(() => {
    if (!drawerOpen) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setDrawerOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [drawerOpen]);

  return (
    <NotificationsProvider>
    <div className="min-h-dvh bg-background">
      <a
        href="#main"
        className="sr-only z-50 rounded-md bg-card px-3 py-2 text-sm font-medium shadow focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
      >
        Skip to content
      </a>

      {/* Desktop sidebar */}
      <aside className="fixed inset-y-0 left-0 hidden w-64 border-r bg-card lg:block print:hidden">
        <SidebarContent />
      </aside>

      {/* Mobile drawer */}
      {drawerOpen ? (
        <div className="fixed inset-0 z-40 lg:hidden">
          <button
            type="button"
            aria-label="Close navigation"
            className="absolute inset-0 bg-slate-950/40"
            onClick={() => setDrawerOpen(false)}
          />
          <aside className="absolute inset-y-0 left-0 w-72 max-w-[85%] border-r bg-card shadow-lg">
            <button
              type="button"
              onClick={() => setDrawerOpen(false)}
              className="absolute top-3.5 right-3 rounded-md p-1 text-muted-foreground hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring"
            >
              <X aria-hidden className="size-5" />
              <span className="sr-only">Close navigation</span>
            </button>
            <SidebarContent onNavigate={() => setDrawerOpen(false)} />
          </aside>
        </div>
      ) : null}

      <div className="lg:pl-64 print:pl-0">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b bg-card/95 px-4 backdrop-blur sm:px-6 print:hidden">
          <button
            type="button"
            onClick={() => setDrawerOpen(true)}
            className="rounded-md p-1.5 text-muted-foreground hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring lg:hidden"
          >
            <Menu aria-hidden className="size-5" />
            <span className="sr-only">Open navigation</span>
          </button>
          <GlobalSearch key={pathname} />
          <NotificationsBell />
        </header>
        <main id="main" tabIndex={-1} className="mx-auto w-full max-w-7xl px-4 py-6 focus:outline-none sm:px-6">
          {children}
        </main>
      </div>
    </div>
    </NotificationsProvider>
  );
}

/** Searches leads (the only searchable module so far) and jumps to the results. */
function GlobalSearch() {
  const router = useRouter();
  const { user } = useSession();
  const [query, setQuery] = useState("");
  if (!can(user, "lead:read")) return <div className="flex-1" />;

  return (
    <form
      role="search"
      className="w-full max-w-md flex-1"
      onSubmit={(event) => {
        event.preventDefault();
        const q = query.trim();
        router.push(q ? `/app/leads?q=${encodeURIComponent(q)}&status=all` : "/app/leads");
      }}
    >
      <SearchInput value={query} onChange={setQuery} label="Search leads" placeholder="Search leads by name, phone or city…" />
    </form>
  );
}
