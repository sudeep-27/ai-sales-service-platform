"use client";

import Link from "next/link";
import { Sparkles } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { can } from "@/features/session/roles";
import { useSession } from "@/features/session/session-provider";
import { formatDateTime } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

import { recommendationsApi } from "../api";
import { recommendHref, scorePercent } from "../form-model";

/** Recommendations made for a lead, on the lead page (staff). */
export function LeadRecommendations({ leadId, canRun }: { leadId: string; canRun: boolean }) {
  const { user } = useSession();
  const allowed = can(user, "recommendation:run");
  const runs = useAsync(
    () => (allowed ? recommendationsApi.list({ leadId, pageSize: 5 }) : Promise.resolve(null)),
    [leadId, allowed],
  );
  if (!allowed) return null;
  return (
    <section
      aria-labelledby="lead-recommendations-heading"
      className="rounded-lg border bg-card p-5"
    >
      <h2 id="lead-recommendations-heading" className="text-sm font-semibold">
        Recommendations
      </h2>
      {runs.status === "error" && !runs.data ? (
        <p className="mt-2 text-sm text-muted-foreground">Could not load recommendations.</p>
      ) : !runs.data ? (
        <Skeleton className="mt-3 h-12" />
      ) : runs.data.items.length === 0 ? (
        <p className="mt-2 text-sm text-muted-foreground">
          None yet. Size a system to see which products fit.
        </p>
      ) : (
        <ul className="mt-3 space-y-2 text-sm">
          {runs.data.items.map((run) => (
            <li key={run.id}>
              <Link
                href={`/app/recommend/runs/${run.id}`}
                className="font-medium hover:text-primary hover:underline"
              >
                {run.top_product_name ?? "No exact match"}
              </Link>
              <p className="text-xs text-muted-foreground">
                {run.category_name} · {formatDateTime(run.created_at)}
                {run.top_score !== null ? ` · match ${scorePercent(run.top_score)}/100` : ""}
                {run.quote_requested_at ? " · requested by the customer" : ""}
              </p>
            </li>
          ))}
        </ul>
      )}
      {canRun ? (
        <Button asChild size="sm" variant="outline" className="mt-4">
          <Link href={recommendHref({ leadId })}>
            <Sparkles aria-hidden />
            Run a recommendation
          </Link>
        </Button>
      ) : null}
    </section>
  );
}
