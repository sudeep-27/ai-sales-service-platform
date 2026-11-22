"use client";

import Link from "next/link";

import { StatusBadge } from "@/components/domain/status-badge";
import { EmptyState, ErrorState } from "@/components/feedback/states";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { formatWindow, todayInputValue } from "@/lib/format";
import { useAsync } from "@/lib/use-async";
import { useNow } from "@/lib/use-now";

import { visitsApi } from "../api";
import { DEFAULT_JOBS_QUERY } from "../query";

/** The technician's dashboard: open jobs, earliest (and any overdue) first. */
export function TechnicianJobsCard() {
  const today = todayInputValue(useNow());
  const jobs = useAsync(
    () => visitsApi.list({ ...DEFAULT_JOBS_QUERY, pageSize: 5 }, today),
    [today],
  );

  return (
    <section aria-labelledby="my-jobs-heading" className="rounded-lg border bg-card">
      <div className="flex items-center justify-between gap-2 border-b px-5 py-3">
        <h2 id="my-jobs-heading" className="text-sm font-semibold">
          My next jobs
        </h2>
        <Button asChild variant="ghost" size="sm">
          <Link href="/app/jobs">All my jobs</Link>
        </Button>
      </div>
      {jobs.data === undefined ? (
        jobs.status === "error" ? (
          <ErrorState description={jobs.error?.message} onRetry={jobs.reload} />
        ) : (
          <div className="space-y-2 p-5">
            <Skeleton className="h-12" />
            <Skeleton className="h-12" />
          </div>
        )
      ) : jobs.data.items.length === 0 ? (
        <EmptyState
          title="No open jobs"
          description="New jobs appear here as soon as the office books you on a visit."
        />
      ) : (
        <ul className="divide-y">
          {jobs.data.items.map((v) => (
            <li
              key={v.id}
              className="flex flex-wrap items-start justify-between gap-3 px-5 py-3 text-sm"
            >
              <div className="min-w-0">
                <Link
                  href={`/app/jobs/${v.id}`}
                  className="font-medium hover:text-primary hover:underline"
                >
                  {formatWindow(v.scheduled_start, v.scheduled_end)}
                </Link>
                <p className="text-xs text-muted-foreground">
                  {v.customer_name} · {v.site_address}
                </p>
              </div>
              <StatusBadge status={v.status} />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
