"use client";

import Link from "next/link";

import { StatusBadge } from "@/components/domain/status-badge";
import { EmptyState, ErrorState } from "@/components/feedback/states";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useAsync } from "@/lib/use-async";
import { useNow } from "@/lib/use-now";

import { ticketsApi } from "../api";
import { DEFAULT_TICKET_QUERY, slaBadge, slaText } from "../query";

/** The technician's open tickets, most urgent deadline first. */
export function MyTicketsCard() {
  const now = useNow();
  const tickets = useAsync(() => ticketsApi.list({ ...DEFAULT_TICKET_QUERY, pageSize: 5 }), []);
  return (
    <section aria-labelledby="my-tickets-heading" className="rounded-lg border bg-card">
      <div className="flex items-center justify-between gap-2 border-b px-5 py-3">
        <h2 id="my-tickets-heading" className="text-sm font-semibold">
          My open tickets
        </h2>
        <Button asChild variant="ghost" size="sm">
          <Link href="/app/tickets">All my tickets</Link>
        </Button>
      </div>
      {tickets.data === undefined ? (
        tickets.status === "error" ? (
          <ErrorState description={tickets.error?.message} onRetry={tickets.reload} />
        ) : (
          <div className="p-5">
            <Skeleton className="h-12" />
          </div>
        )
      ) : tickets.data.items.length === 0 ? (
        <EmptyState title="No open tickets" description="Tickets assigned to you appear here." />
      ) : (
        <ul className="divide-y">
          {tickets.data.items.map((t) => (
            <li
              key={t.id}
              className="flex flex-wrap items-start justify-between gap-3 px-5 py-3 text-sm"
            >
              <div className="min-w-0">
                <Link
                  href={`/app/tickets/${t.id}`}
                  className="font-medium hover:text-primary hover:underline"
                >
                  {t.subject}
                </Link>
                <p className="text-xs text-muted-foreground">
                  {t.ticket_number} · {t.customer_name} · {slaText(t.sla_due_at, t.sla_state, now)}
                </p>
              </div>
              <span className="flex gap-2">
                <StatusBadge status={t.priority} />
                <StatusBadge status={slaBadge(t.sla_state)} />
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
