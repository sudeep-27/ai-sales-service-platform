"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ArrowRight, Cctv, Droplets, SlidersHorizontal, Sun, type LucideIcon } from "lucide-react";

import { PageHeader } from "@/components/app/page-header";
import { AccessDenied, EmptyState, ErrorState } from "@/components/feedback/states";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { quotationsApi } from "@/features/quotations/api";
import { can } from "@/features/session/roles";
import { useSession } from "@/features/session/session-provider";
import { formatDateTime } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

import { recommendationsApi, type RecommendationCategory } from "../api";
import { scorePercent } from "../form-model";

export const CATEGORY_ICONS: Record<RecommendationCategory, LucideIcon> = {
  solar: Sun,
  cctv: Cctv,
  purifier: Droplets,
};

const crumbs = [{ label: "Dashboard", href: "/app" }, { label: "Recommendations" }];

export function RecommendHome() {
  const { user } = useSession();
  if (!can(user, "recommendation:run")) {
    return (
      <>
        <PageHeader title="Recommendations" breadcrumbs={crumbs} />
        <AccessDenied description="Recommendations are for customers, sales executives and admins." />
      </>
    );
  }
  return <RecommendHomeContent />;
}

/** Who a staff member is recommending for (from ?lead= or ?customer=), shown as a banner. */
export function useRecommendationContext() {
  const params = useSearchParams();
  const leadId = params.get("lead");
  const customerId = params.get("customer");
  const context = useAsync(async () => {
    if (leadId) {
      const lead = await quotationsApi.getLead(leadId);
      return {
        label: `${lead.customer_name} · lead ${lead.lead_number}`,
        leadId,
        customerId: null,
      };
    }
    if (customerId) {
      const customer = await quotationsApi.getCustomer(customerId);
      return { label: customer.full_name, leadId: null, customerId };
    }
    return null;
  }, [leadId, customerId]);
  const query = leadId
    ? `?lead=${encodeURIComponent(leadId)}`
    : customerId
      ? `?customer=${encodeURIComponent(customerId)}`
      : "";
  return { context, query, leadId, customerId };
}

function RecommendHomeContent() {
  const { user } = useSession();
  const isCustomer = user.role === "customer";
  const forms = useAsync(() => recommendationsApi.questionnaires(), []);
  const { context, query } = useRecommendationContext();
  const runs = useAsync(() => recommendationsApi.list({ pageSize: 10 }), []);

  return (
    <>
      <PageHeader
        title={isCustomer ? "Find the right product" : "Recommendations"}
        description={
          isCustomer
            ? "Answer a few questions and we suggest products that fit, with the reasons. Prices are indicative; the final quotation follows a site survey."
            : "Size a system with a customer and see which products fit and why. Scores come from transparent rules, not a trained model."
        }
        breadcrumbs={crumbs}
        actions={
          can(user, "catalog:manage") ? (
            <Button asChild variant="outline">
              <Link href="/app/recommend/settings">
                <SlidersHorizontal aria-hidden />
                Scoring weights
              </Link>
            </Button>
          ) : null
        }
      />
      {context.data ? (
        <p className="mb-4 rounded-md border bg-secondary/40 px-3 py-2 text-sm">
          Recommending for <span className="font-medium">{context.data.label}</span>. The result is
          saved on their record.
        </p>
      ) : null}

      <section aria-labelledby="categories-heading" className="mb-8">
        <h2 id="categories-heading" className="mb-3 text-sm font-semibold">
          What are you looking for?
        </h2>
        {forms.status === "error" && !forms.data ? (
          <ErrorState description={forms.error?.message} onRetry={forms.reload} />
        ) : !forms.data ? (
          <div className="grid gap-4 sm:grid-cols-3">
            <Skeleton className="h-32" />
            <Skeleton className="h-32" />
            <Skeleton className="h-32" />
          </div>
        ) : forms.data.length === 0 ? (
          <EmptyState
            title="No categories to recommend"
            description="Recommendations cover solar, CCTV and water purifiers once those categories exist in the catalogue."
          />
        ) : (
          <ul className="grid gap-4 sm:grid-cols-3">
            {forms.data.map((form) => {
              const Icon = CATEGORY_ICONS[form.category];
              return (
                <li key={form.category}>
                  <Link
                    href={`/app/recommend/${form.category}${query}`}
                    className="group flex h-full flex-col gap-2 rounded-lg border bg-card p-5 transition-colors hover:border-primary focus-visible:outline-2 focus-visible:outline-ring"
                  >
                    <Icon aria-hidden className="size-6 text-primary" />
                    <span className="font-semibold">{form.title}</span>
                    <span className="text-sm text-muted-foreground">{form.intro}</span>
                    <span className="mt-auto inline-flex items-center gap-1 text-sm font-medium text-primary">
                      Start{" "}
                      <ArrowRight
                        aria-hidden
                        className="size-4 transition-transform group-hover:translate-x-0.5"
                      />
                    </span>
                  </Link>
                </li>
              );
            })}
          </ul>
        )}
      </section>

      <section aria-labelledby="history-heading">
        <h2 id="history-heading" className="mb-3 text-sm font-semibold">
          {isCustomer ? "Your recommendations" : "Recent recommendations"}
        </h2>
        {runs.status === "error" && !runs.data ? (
          <ErrorState description={runs.error?.message} onRetry={runs.reload} />
        ) : !runs.data ? (
          <Skeleton className="h-24" />
        ) : runs.data.items.length === 0 ? (
          <p className="text-sm text-muted-foreground">None yet.</p>
        ) : (
          <ul className="divide-y rounded-lg border bg-card">
            {runs.data.items.map((run) => (
              <li
                key={run.id}
                className="flex flex-wrap items-center justify-between gap-3 px-5 py-3 text-sm"
              >
                <div className="min-w-0">
                  <Link
                    href={`/app/recommend/runs/${run.id}`}
                    className="font-medium hover:text-primary hover:underline"
                  >
                    {run.category_name}: {run.top_product_name ?? "no exact match"}
                  </Link>
                  <p className="text-xs text-muted-foreground">
                    {formatDateTime(run.created_at)}
                    {!isCustomer && run.customer_name ? ` · ${run.customer_name}` : ""}
                    {run.lead_number ? ` · ${run.lead_number}` : ""}
                    {run.quote_requested_at ? " · quote requested" : ""}
                  </p>
                </div>
                {run.top_score !== null ? (
                  <span className="text-xs text-muted-foreground">
                    Best match {scorePercent(run.top_score)}/100
                  </span>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
