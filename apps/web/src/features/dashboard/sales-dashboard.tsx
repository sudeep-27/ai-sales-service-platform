"use client";

import Link from "next/link";
import { AlarmClock, Flame, IndianRupee, Trophy } from "lucide-react";

import { PageHeader } from "@/components/app/page-header";
import { BarList, ColumnChart, type Datum } from "@/components/charts/charts";
import { KpiCard } from "@/components/data/kpi-card";
import { EmptyState, ErrorState } from "@/components/feedback/states";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { PendingFeedbackCard } from "@/features/feedback/components/feedback-cards";
import { TechnicianJobsCard } from "@/features/fieldservice/components/technician-today";
import { LowStockCard } from "@/features/inventory/components/low-stock-card";
import type { LeadBrief, LeadSummary } from "@/features/leads/api";
import { LeadScoreBadge } from "@/features/leads/components/lead-badges";
import { useLeadsRepository } from "@/features/leads/leads-provider";
import { LEAD_STATUS_LABELS } from "@/features/leads/types";
import { ROLE_LABELS, can } from "@/features/session/roles";
import { useSession } from "@/features/session/session-provider";
import { MyTicketsCard } from "@/features/support/components/my-tickets-card";
import {
  formatDate,
  formatMoney,
  formatNumber,
  formatPercent,
  formatRelativeDays,
} from "@/lib/format";
import { useAsync } from "@/lib/use-async";
import { useNow } from "@/lib/use-now";

export function Dashboard() {
  const { user } = useSession();
  if (!can(user, "dashboard:sales")) {
    return (
      <>
        <PageHeader
          title={`Welcome, ${user.name.split(" ")[0]}`}
          description={`${ROLE_LABELS[user.role]} workspace`}
        />
        {can(user, "inventory:read") ? (
          <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <LowStockCard />
          </div>
        ) : null}
        {user.role === "customer" ? <PendingFeedbackCard /> : null}
        {user.role === "technician" ? (
          <div className="grid gap-6 xl:grid-cols-2">
            <TechnicianJobsCard />
            <MyTicketsCard />
          </div>
        ) : (
          <div className="rounded-lg border bg-card">
            <EmptyState
              title="Your quotations, orders, products and service requests"
              description="Find the right solar, CCTV or purifier system for you, see the quotations we sent you, follow your orders and installation visits, check the warranty on everything we installed, and report a problem."
              action={
                <span className="flex flex-wrap justify-center gap-2">
                  <Button asChild size="sm">
                    <Link href="/app/recommend">Find the right product</Link>
                  </Button>
                  <Button asChild size="sm" variant="outline">
                    <Link href="/app/quotations">My quotations</Link>
                  </Button>
                  <Button asChild size="sm" variant="outline">
                    <Link href="/app/orders">My orders</Link>
                  </Button>
                  <Button asChild size="sm" variant="outline">
                    <Link href="/app/assets">My products</Link>
                  </Button>
                  <Button asChild size="sm" variant="outline">
                    <Link href="/app/tickets">My service requests</Link>
                  </Button>
                </span>
              }
            />
          </div>
        )}
      </>
    );
  }
  return <SalesDashboard />;
}

function SalesDashboard() {
  const repository = useLeadsRepository();
  const { user } = useSession();
  const summary = useAsync(() => repository.summary(), [], repository);
  const mine = summary.data ? summary.data.scope === "mine" : user.role !== "admin";

  return (
    <>
      <PageHeader
        title={mine ? "My pipeline" : "Sales overview"}
        description={
          mine
            ? "Your open leads, follow-ups and results."
            : "Team pipeline, follow-up discipline and results."
        }
        actions={
          <Button asChild variant="outline">
            <Link href="/app/leads">View all leads</Link>
          </Button>
        }
      />
      {can(user, "inventory:read") ? (
        <section aria-label="Operations" className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <LowStockCard />
        </section>
      ) : null}
      {summary.status === "error" && !summary.data ? (
        <div className="rounded-lg border bg-card">
          <ErrorState description={summary.error?.message} onRetry={summary.reload} />
        </div>
      ) : (
        <DashboardBody data={summary.data} />
      )}
    </>
  );
}

function DashboardBody({ data }: { data: LeadSummary | undefined }) {
  const now = useNow();
  const stageData: Datum[] | undefined = data?.by_status.map((s) => ({
    label: LEAD_STATUS_LABELS[s.status],
    value: s.count,
  }));
  const weekly: Datum[] | undefined = data?.new_per_week.map((w, i, all) => ({
    label: i === all.length - 1 ? "This wk" : formatDate(w.week_start).replace(/ \d{4}$/, ""),
    value: w.count,
  }));
  const closed = data ? data.won_90d + data.lost_90d : 0;

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          label="Open pipeline"
          icon={IndianRupee}
          value={data ? formatMoney(data.open_pipeline, { compact: true }) : undefined}
          detail={
            data ? `${formatNumber(data.open_count)} open leads (estimated value)` : undefined
          }
          href="/app/leads"
        />
        <KpiCard
          label="Hot leads"
          icon={Flame}
          value={data ? formatNumber(data.hot_count) : undefined}
          detail="Score ≥ 70 — call these first"
          href="/app/leads?sort=score"
          linkLabel="Prioritise"
        />
        <KpiCard
          label="Overdue follow-ups"
          icon={AlarmClock}
          tone={data && data.overdue_count > 0 ? "attention" : "default"}
          value={data ? formatNumber(data.overdue_count) : undefined}
          detail="Follow-up date has passed"
          href="/app/leads?overdue=1&sort=nextFollowUpAt&dir=asc"
          linkLabel="Review"
        />
        <KpiCard
          label="Win rate (90 days)"
          icon={Trophy}
          value={
            data
              ? data.win_rate_90d === null
                ? "—"
                : formatPercent(Number(data.win_rate_90d))
              : undefined
          }
          detail={data ? `${data.won_90d} won of ${closed} closed` : undefined}
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Panel
          title="Open leads by stage"
          description="Where open opportunities are sitting right now."
        >
          {stageData ? (
            <BarList title="Open leads by stage" data={stageData} valueHeader="Leads" />
          ) : (
            <ChartSkeleton />
          )}
        </Panel>
        <Panel
          title="New leads per week"
          description="Enquiries created in each of the last 8 weeks."
        >
          {weekly ? (
            <ColumnChart title="New leads per week" data={weekly} valueHeader="New leads" />
          ) : (
            <ChartSkeleton />
          )}
        </Panel>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Panel title="Needs attention" description="Overdue follow-ups, oldest first.">
          {!data ? (
            <ListSkeleton />
          ) : data.overdue.length === 0 ? (
            <p className="py-6 text-center text-sm text-muted-foreground">
              No overdue follow-ups. Nicely done.
            </p>
          ) : (
            <LeadList
              leads={data.overdue}
              right={(lead) => (
                <span className="text-xs font-medium text-danger">
                  {formatRelativeDays(lead.next_follow_up_at, now)}
                </span>
              )}
            />
          )}
        </Panel>
        <Panel title="Highest-priority leads" description="Top open leads by the rule-based score.">
          {!data ? (
            <ListSkeleton />
          ) : data.top.length === 0 ? (
            <p className="py-6 text-center text-sm text-muted-foreground">No open leads yet.</p>
          ) : (
            <LeadList
              leads={data.top}
              right={(lead) => <LeadScoreBadge score={lead.score} band={lead.band} />}
            />
          )}
        </Panel>
      </div>

      {data?.team ? (
        <Panel title="Team" description="Open workload and results per salesperson (last 90 days).">
          <TeamTable rows={data.team} />
        </Panel>
      ) : null}
    </div>
  );
}

function Panel({
  title,
  description,
  children,
}: {
  title: string;
  description: string;
  children: React.ReactNode;
}) {
  return (
    <section className="rounded-lg border bg-card p-5" aria-label={title}>
      <div className="mb-4">
        <h2 className="text-sm font-semibold">{title}</h2>
        <p className="text-xs text-muted-foreground">{description}</p>
      </div>
      {children}
    </section>
  );
}

function LeadList({
  leads,
  right,
}: {
  leads: LeadBrief[];
  right: (lead: LeadBrief) => React.ReactNode;
}) {
  return (
    <ul className="divide-y">
      {leads.map((lead) => (
        <li key={lead.id} className="flex items-center justify-between gap-3 py-2.5">
          <div className="min-w-0">
            <Link
              href={`/app/leads/${lead.id}`}
              className="truncate text-sm font-medium hover:text-primary hover:underline"
            >
              {lead.customer_name}
            </Link>
            <p className="text-xs text-muted-foreground">
              {LEAD_STATUS_LABELS[lead.status]} · {lead.city ?? "—"} ·{" "}
              {formatMoney(lead.estimated_value, { compact: true })}
            </p>
          </div>
          {right(lead)}
        </li>
      ))}
    </ul>
  );
}

function TeamTable({ rows }: { rows: NonNullable<LeadSummary["team"]> }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[560px] text-sm">
        <caption className="sr-only">Team workload and results</caption>
        <thead className="border-b text-left text-xs text-muted-foreground">
          <tr>
            <th scope="col" className="py-2 font-medium">
              Salesperson
            </th>
            <th scope="col" className="py-2 text-right font-medium">
              Open
            </th>
            <th scope="col" className="py-2 text-right font-medium">
              Overdue
            </th>
            <th scope="col" className="py-2 text-right font-medium">
              Open pipeline
            </th>
            <th scope="col" className="py-2 text-right font-medium">
              Won (90d)
            </th>
            <th scope="col" className="py-2 text-right font-medium">
              Won order value
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.user_id ?? "unassigned"} className="border-b last:border-0">
              <th scope="row" className="py-2.5 text-left font-medium">
                <Link
                  href={`/app/leads?owner=${row.user_id ?? "unassigned"}`}
                  className="hover:text-primary hover:underline"
                >
                  {row.name}
                </Link>
              </th>
              <td className="tabular py-2.5 text-right">{row.open}</td>
              <td
                className={`tabular py-2.5 text-right ${row.overdue > 0 ? "font-medium text-danger" : ""}`}
              >
                {row.overdue}
              </td>
              <td className="tabular py-2.5 text-right">
                {formatMoney(row.pipeline, { compact: true })}
              </td>
              <td className="tabular py-2.5 text-right">{row.won_90d}</td>
              <td className="tabular py-2.5 text-right">
                {formatMoney(row.won_value_90d, { compact: true })}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-3 text-xs text-muted-foreground">
        Won order value is the total of the orders these leads became, not the estimate.
      </p>
    </div>
  );
}

function ChartSkeleton() {
  return <Skeleton className="h-[180px] w-full" />;
}

function ListSkeleton() {
  return (
    <div className="space-y-3">
      {Array.from({ length: 4 }, (_, i) => (
        <Skeleton key={i} className="h-9 w-full" />
      ))}
    </div>
  );
}
