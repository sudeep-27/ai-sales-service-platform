"use client";

import { useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { LogOut } from "lucide-react";

import { Button } from "@/components/ui/button";
import { ROLE_LABELS, initials } from "@/features/session/roles";
import { useSession } from "@/features/session/session-provider";
import { cn } from "@/lib/utils";

import { BrandLink } from "./brand";
import { isActive, navForUser } from "./nav-config";

export function SidebarContent({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  const { user, signOut } = useSession();
  const [signingOut, setSigningOut] = useState(false);
  const sections = navForUser(user);

  return (
    <div className="flex h-full flex-col">
      <div className="flex h-14 items-center border-b px-4">
        <BrandLink href="/app" />
      </div>
      <nav aria-label="Main" className="flex-1 space-y-5 overflow-y-auto px-3 py-4">
        {sections.map((section) => (
          <div key={section.label}>
            <p className="px-2 pb-1.5 text-[11px] font-semibold tracking-wider text-muted-foreground uppercase">
              {section.label}
            </p>
            <ul className="space-y-0.5">
              {section.items.map((item) => {
                const active = isActive(pathname, item.href);
                if (item.plannedPhase !== undefined) {
                  return (
                    <li key={item.href}>
                      <span
                        aria-disabled="true"
                        title={`Planned for Phase ${item.plannedPhase} of the roadmap`}
                        className="flex cursor-not-allowed items-center gap-2.5 rounded-md px-2 py-1.5 text-sm text-muted-foreground/70"
                      >
                        <item.icon aria-hidden className="size-4" />
                        <span className="flex-1">{item.label}</span>
                        <span className="rounded border px-1.5 text-[10px] font-medium">
                          <span className="sr-only">Not available yet, planned for </span>Phase {item.plannedPhase}
                        </span>
                      </span>
                    </li>
                  );
                }
                return (
                  <li key={item.href}>
                    <Link
                      href={item.href}
                      onClick={onNavigate}
                      aria-current={active ? "page" : undefined}
                      className={cn(
                        "flex items-center gap-2.5 rounded-md px-2 py-1.5 text-sm transition-colors focus-visible:outline-2 focus-visible:outline-ring",
                        active
                          ? "bg-primary/10 font-medium text-primary"
                          : "text-foreground/80 hover:bg-accent hover:text-foreground",
                      )}
                    >
                      <item.icon aria-hidden className="size-4" />
                      {item.label}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>
      <div className="space-y-2 border-t p-3">
        <div className="flex items-center gap-2.5 px-1">
          <span aria-hidden className="flex size-8 items-center justify-center rounded-full bg-secondary text-xs font-semibold">
            {initials(user.name)}
          </span>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-medium">{user.name}</p>
            <p className="truncate text-xs text-muted-foreground">{ROLE_LABELS[user.role]}</p>
          </div>
          <Button
            variant="ghost"
            size="icon"
            className="size-8"
            disabled={signingOut}
            onClick={async () => {
              setSigningOut(true);
              await signOut();
            }}
          >
            <LogOut aria-hidden />
            <span className="sr-only">Sign out</span>
          </Button>
        </div>
      </div>
    </div>
  );
}
