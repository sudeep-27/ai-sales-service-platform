"use client";

import Link from "next/link";
import { BellOff, PackageMinus } from "lucide-react";
import { useState } from "react";

import { PageHeader } from "@/components/app/page-header";
import { EmptyState, ErrorState } from "@/components/feedback/states";
import { useToast } from "@/components/feedback/toaster";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDateTime } from "@/lib/format";
import { useAsync } from "@/lib/use-async";
import { cn } from "@/lib/utils";

import { listNotifications, markAllRead, markRead, safeLink } from "./api";
import { useNotifications } from "./notifications-store";

export function NotificationsPage() {
  const result = useAsync(() => listNotifications({ limit: 50 }), []);
  const { refresh: refreshBell } = useNotifications();
  const toast = useToast();
  const [busy, setBusy] = useState(false);

  const onRead = async (id: string) => {
    try {
      await markRead(id);
      result.reload();
      refreshBell();
    } catch (error) {
      toast.error("Could not update the notification", error instanceof Error ? error.message : undefined);
    }
  };

  const onReadAll = async () => {
    setBusy(true);
    try {
      const { updated } = await markAllRead();
      toast.success(updated ? `Marked ${updated} as read` : "Nothing to mark");
      result.reload();
      refreshBell();
    } catch (error) {
      toast.error("Could not update notifications", error instanceof Error ? error.message : undefined);
    } finally {
      setBusy(false);
    }
  };

  const items = result.data?.items;
  return (
    <>
      <PageHeader
        title="Notifications"
        description="Alerts that need your attention, such as products running low on stock."
        breadcrumbs={[{ label: "Dashboard", href: "/app" }, { label: "Notifications" }]}
        actions={
          <Button variant="outline" onClick={onReadAll} disabled={busy || !result.data?.unread_count}>
            Mark all as read
          </Button>
        }
      />
      <div className="rounded-lg border bg-card">
        {result.status === "error" && !items ? (
          <ErrorState description={result.error?.message} onRetry={result.reload} />
        ) : !items ? (
          <div className="space-y-3 p-4">
            {Array.from({ length: 4 }, (_, i) => (
              <Skeleton key={i} className="h-14 w-full" />
            ))}
          </div>
        ) : items.length === 0 ? (
          <EmptyState title="You're all caught up" description="New alerts will appear here." />
        ) : (
          <ul className="divide-y">
            {items.map((n) => {
              const link = safeLink(n.link);
              const Icon = n.kind === "low_stock" ? PackageMinus : BellOff;
              return (
                <li key={n.id} className={cn("flex items-start gap-3 px-4 py-3", !n.read_at && "bg-primary/5")}>
                  <Icon aria-hidden className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
                  <div className="min-w-0 flex-1 space-y-0.5">
                    <p className={cn("text-sm", !n.read_at && "font-medium")}>
                      {link ? (
                        <Link href={link} className="hover:text-primary hover:underline focus-visible:outline-2 focus-visible:outline-ring">
                          {n.title}
                        </Link>
                      ) : (
                        n.title
                      )}
                      {!n.read_at ? <span className="sr-only"> (unread)</span> : null}
                    </p>
                    {n.body ? <p className="text-sm text-muted-foreground">{n.body}</p> : null}
                    <p className="text-xs text-muted-foreground">{formatDateTime(n.created_at)}</p>
                  </div>
                  {!n.read_at ? (
                    <Button variant="ghost" size="sm" onClick={() => onRead(n.id)}>
                      Mark read
                    </Button>
                  ) : null}
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </>
  );
}
