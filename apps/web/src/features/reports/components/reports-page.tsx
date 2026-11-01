"use client";

import { useMemo, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import {
  AlarmClock,
  CalendarRange,
  Download,
  HandCoins,
  IndianRupee,
  ReceiptText,
  Target,
  Timer,
  Trophy,
  Users,
  Wrench,
} from "lucide-react";

import { PageHeader } from "@/components/app/page-header";
import { BarList, ColumnChart, type Datum } from "@/components/charts/charts";
import { KpiCard } from "@/components/data/kpi-card";
import { AccessDenied, ErrorState } from "@/components/feedback/states";
import { Button } from "@/components/ui/button";
import { Input, Label, Select } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { can } from "@/features/session/roles";
import { useSession } from "@/features/session/session-provider";
import { formatDate, formatDateTime, formatMoney, formatNumber, todayInputValue } from "@/lib/format";
import { useAsync } from "@/lib/use-async";
import { useNow } from "@/lib/use-now";

import { reportsApi, type ReportOverview } from "../api";
import {
  PRESETS,
  type PresetKey,
  funnelData,
  hoursText,
  isIsoDate,
  moneyData,
  monthlyCsv,
  rateText,
  readPeriod,
  shortMonth,
} from "../query";

export function ReportsPage() {
  const { user } = useSession();
  if (!can(user, "report:read")) {
    return (
      <>
        <PageHeader title="Reports" />
        <div className="rounded-lg border bg-card">
          <AccessDenied description="Business reports are available to administrators." />
        </div>
      </>
    );
  }
  return <ReportsContent />;
}

function ReportsContent() {
  const now = useNow();
  const today = todayInputValue(now);
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const choice = useMemo(
    () => readPeriod(new URLSearchParams(searchParams.toString()), today),
    [searchParams, today],
  );
  const report = useAsync(() => reportsApi.overview(choice.query), [choice.query]);
  const data = report.data;

  const go = (params: Record<string, string>) => {
    const qs = new URLSearchParams(params).toString();
    router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
  };

  return (
    <>
      <PageHeader
        title="Reports"
        description="Sales, leads, service and field work, calculated by the server from the records."
        actions={
          <Button
            variant="outline"
            disabled={!data}
            title={data ? undefined : "Available once the report has loaded"}
            onClick={() => data && downloadCsv(data)}
          >
            <Download aria-hidden className="size-4" />
            Monthly CSV
          </Button>
        }
      />
      <PeriodPicker
        preset={choice.preset}
        from={choice.query.from ?? ""}
        to={choice.query.to ?? ""}
        today={today}
        onPreset={(key) => go(key === "6m" ? {} : { period: key })}
        onCustom={(from, to) => go({ from, to })}
      />
      {data ? (
        <p className="mb-6 text-xs text-muted-foreground">
          {formatDate(data.period.start)} to {formatDate(data.period.end)} · {data.period.months}{" "}
          {data.period.months === 1 ? "month" : "months"} · figures marked <em>today</em> ignore the period ·
          generated {formatDateTime(data.generated_at)}
        </p>
      ) : null}
      {report.status === "error" && !data ? (
        <div className="rounded-lg border bg-card">
          <ErrorState description={report.error?.message} onRetry={report.reload} />
        </div>
      ) : (
        <div className="space-y-10">
          <SalesSection data={data} />
          <LeadsSection data={data} />
          <ServiceSection data={data} />
          <TechniciansSection data={data} />
          <RecommendationsSection data={data} />
          <ForecastSection data={data} />
        </div>
      )}
    </>
  );
}

function PeriodPicker({
  preset,
  from,
  to,
  today,
  onPreset,
  onCustom,
}: {
  preset: PresetKey;
  from: string;
  to: string;
  today: string;
  onPreset: (key: PresetKey) => void;
  onCustom: (from: string, to: string) => void;
}) {
  const [custom, setCustom] = useState<{ from: string; to: string } | null>(null);
  const showCustom = custom !== null || preset === "custom";
  const range = custom ?? { from, to };
  const valid = isIsoDate(range.from) && isIsoDate(range.to) && range.from <= range.to;
  return (
    <section aria-label="Report period" className="mb-3 flex flex-wrap items-end gap-3">
      <div className="space-y-1.5">
        <Label htmlFor="report-period">Period</Label>
        <Select
          id="report-period"
          className="w-44"
          value={showCustom ? "custom" : preset}
          onChange={(e) => {
            const value = e.target.value as PresetKey;
            if (value === "custom") {
              setCustom({ from, to });
            } else {
              setCustom(null);
              onPreset(value);
            }
          }}
        >
          {PRESETS.map((p) => (
            <option key={p.key} value={p.key}>
              {p.label}
            </option>
          ))}
          <option value="custom">Custom dates</option>
        </Select>
      </div>
      {showCustom ? (
        <form
          className="flex flex-wrap items-end gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (valid) {
              onCustom(range.from, range.to);
              setCustom(null);
            }
          }}
        >
          <div className="space-y-1.5">
            <Label htmlFor="report-from">From</Label>
            <Input
              id="report-from"
              type="date"
              max={today}
              value={range.from}
              onChange={(e) => setCustom({ ...range, from: e.target.value })}
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="report-to">To</Label>
            <Input
              id="report-to"
              type="date"
              value={range.to}
              onChange={(e) => setCustom({ ...range, to: e.target.value })}
            />
          </div>
          <Button type="submit" disabled={!valid} title={valid ? undefined : "Choose a start date on or before the end date"}>
            <CalendarRange aria-hidden className="size-4" />
            Apply
          </Button>
          <p className="basis-full text-xs text-muted-foreground">Up to 24 calendar months.</p>
        </form>
      ) : null}
    </section>
  );
}

// ------------------------------------------------------------------------------ sections

function Section({ title, description, children }: { title: string; description: string; children: React.ReactNode }) {
  return (
    <section aria-label={title} className="space-y-4">
      <div>
        <h2 className="text-base font-semibold">{title}</h2>
        <p className="text-sm text-muted-foreground">{description}</p>
      </div>
      {children}
    </section>
  );
}

function Panel({ title, description, children }: { title: string; description?: string; children: React.ReactNode }) {
  return (
    <section className="rounded-lg border bg-card p-5" aria-label={title}>
      <div className="mb-4">
        <h3 className="text-sm font-semibold">{title}</h3>
        {description ? <p className="text-xs text-muted-foreground">{description}</p> : null}
      </div>
      {children}
    </section>
  );
}

function SalesSection({ data }: { data: ReportOverview | undefined }) {
  const s = data?.sales;
  const monthly: Datum[] | undefined = s?.monthly.map((m) => ({
    label: shortMonth(m.label),
    value: Number(m.booked), // bar length only
    display: formatMoney(m.booked, { compact: true }),
  }));
  return (
    <Section title="Sales" description="Orders placed in the period (not cancelled, incl. GST) and payments received in it.">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          label="Booked"
          icon={IndianRupee}
          value={s ? formatMoney(s.booked, { compact: true }) : undefined}
          detail={s ? `${formatNumber(s.orders)} orders · ${s.cancelled_orders} cancelled` : undefined}
          href="/app/orders?status=all"
          linkLabel="Orders"
        />
        <KpiCard
          label="Collected"
          icon={HandCoins}
          value={s ? formatMoney(s.collected, { compact: true }) : undefined}
          detail={s ? `${formatNumber(s.payments)} payments (voided ones excluded)` : undefined}
        />
        <KpiCard
          label="Average order value"
          icon={ReceiptText}
          value={s ? (s.average_order_value === null ? "—" : formatMoney(s.average_order_value, { compact: true })) : undefined}
          detail="Booked ÷ orders"
        />
        <KpiCard
          label="To collect (today)"
          icon={AlarmClock}
          tone={s && s.orders_with_balance > 0 ? "attention" : "default"}
          value={s ? formatMoney(s.outstanding, { compact: true }) : undefined}
          detail={s ? `${formatNumber(s.orders_with_balance)} orders with a balance` : undefined}
          href="/app/orders?payment=outstanding"
          linkLabel="Review"
        />
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <Panel title="Booked per month" description="Order value by the month the order was placed (IST).">
          {monthly && s ? (
            <>
              <ColumnChart title="Booked per month" data={monthly} valueHeader="Booked" />
              <MonthlySalesTable rows={s.monthly} />
            </>
          ) : (
            <ChartSkeleton />
          )}
        </Panel>
        <div className="space-y-6">
          <Panel title="By category" description="Line totals of orders placed in the period.">
            {s ? <BarsOrEmpty title="Booked by category" data={moneyData(s.by_category)} valueHeader="Booked" /> : <ChartSkeleton />}
          </Panel>
          <Panel title="By salesperson" description="Credited to whoever prepared the accepted quotation.">
            {s ? (
              <BarsOrEmpty title="Booked by salesperson" data={moneyData(s.by_salesperson)} valueHeader="Booked" />
            ) : (
              <ChartSkeleton />
            )}
          </Panel>
        </div>
      </div>
      <Panel title="Top products" description="The five products with the highest order value in the period.">
        {!s ? (
          <ChartSkeleton />
        ) : s.top_products.length === 0 ? (
          <Empty text="No orders in this period." />
        ) : (
          <SimpleTable
            caption="Top products"
            head={["Product", "SKU", "Quantity", "Value"]}
            rows={s.top_products.map((p) => [p.name, p.sku, p.quantity, formatMoney(p.amount)])}
          />
        )}
      </Panel>
    </Section>
  );
}

function MonthlySalesTable({ rows }: { rows: ReportOverview["sales"]["monthly"] }) {
  return (
    <details className="mt-4 text-sm">
      <summary className="cursor-pointer text-xs font-medium text-primary">Show the numbers</summary>
      <div className="mt-2">
        <SimpleTable
          caption="Sales per month"
          head={["Month", "Orders", "Booked", "Collected"]}
          rows={rows.map((m) => [m.label, formatNumber(m.orders), formatMoney(m.booked), formatMoney(m.collected)])}
        />
      </div>
    </details>
  );
}

function LeadsSection({ data }: { data: ReportOverview | undefined }) {
  const l = data?.leads;
  return (
    <Section title="Leads" description="Leads created in the period, followed to today.">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          label="Leads created"
          icon={Users}
          value={l ? formatNumber(l.created) : undefined}
          detail={l ? `${l.still_open} still open` : undefined}
          href="/app/leads"
        />
        <KpiCard
          label="Conversion"
          icon={Target}
          value={l ? rateText(l.conversion_rate) : undefined}
          detail={l ? `${l.won} won of ${l.created} created` : undefined}
        />
        <KpiCard
          label="Win rate"
          icon={Trophy}
          value={l ? rateText(l.win_rate) : undefined}
          detail={l ? `${l.won} won of ${l.won + l.lost} closed` : undefined}
        />
        <KpiCard
          label="Time to win"
          icon={Timer}
          value={l ? (l.average_days_to_win === null ? "—" : `${l.average_days_to_win} days`) : undefined}
          detail="Average, from enquiry to accepted quotation"
        />
      </div>
      <div className="grid gap-6 lg:grid-cols-3">
        <Panel title="Funnel" description="Quoted = a quotation was sent.">
          {l ? <BarList title="Lead funnel" data={funnelData(l)} valueHeader="Leads" /> : <ChartSkeleton />}
        </Panel>
        <Panel title="By source" description="Where leads came from and how many were won.">
          {!l ? (
            <ChartSkeleton />
          ) : l.by_source.length === 0 ? (
            <Empty text="No leads in this period." />
          ) : (
            <SimpleTable
              caption="Leads by source"
              head={["Source", "Created", "Won", "Conversion"]}
              rows={l.by_source.map((r) => [r.label, String(r.created), String(r.won), rateText(r.conversion_rate)])}
            />
          )}
        </Panel>
        <Panel title="Open pipeline (today)" description="Every open lead by stage, with estimated value.">
          {l ? (
            <BarList
              title="Open pipeline by stage"
              data={l.pipeline.map((p) => ({
                label: p.label,
                value: p.count,
                display: `${p.count}`,
              }))}
              valueHeader="Open leads"
            />
          ) : (
            <ChartSkeleton />
          )}
        </Panel>
      </div>
    </Section>
  );
}

function ServiceSection({ data }: { data: ReportOverview | undefined }) {
  const s = data?.service;
  const monthly: Datum[] | undefined = s?.monthly.map((m) => ({ label: shortMonth(m.label), value: m.raised }));
  const finished = s ? s.sla_met + s.sla_missed : 0;
  return (
    <Section title="Service" description="Tickets raised in the period. A ticket meets its SLA if it was resolved or closed by its deadline.">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          label="Tickets raised"
          icon={Wrench}
          value={s ? formatNumber(s.raised) : undefined}
          detail={s ? `${s.resolved} resolved · ${s.still_open} open` : undefined}
          href="/app/tickets"
        />
        <KpiCard
          label="SLA met"
          icon={Target}
          value={s ? rateText(s.sla_met_rate) : undefined}
          detail={s ? `${s.sla_met} of ${finished} finished tickets` : undefined}
        />
        <KpiCard
          label="Time to resolve"
          icon={Timer}
          value={s ? hoursText(s.average_resolution_hours) : undefined}
          detail="Average, from raised to resolved"
        />
        <KpiCard
          label="Past deadline (today)"
          icon={AlarmClock}
          tone={s && s.open_past_due > 0 ? "attention" : "default"}
          value={s ? formatNumber(s.open_past_due) : undefined}
          detail="Open tickets whose SLA deadline has passed"
          href="/app/tickets?view=breaching"
          linkLabel="Review"
        />
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <Panel title="Tickets raised per month">
          {monthly && s ? (
            <>
              <ColumnChart title="Tickets raised per month" data={monthly} valueHeader="Raised" />
              <details className="mt-4 text-sm">
                <summary className="cursor-pointer text-xs font-medium text-primary">Show the numbers</summary>
                <div className="mt-2">
                  <SimpleTable
                    caption="Tickets per month"
                    head={["Month", "Raised", "Resolved"]}
                    rows={s.monthly.map((m) => [m.label, String(m.raised), String(m.resolved)])}
                  />
                </div>
              </details>
            </>
          ) : (
            <ChartSkeleton />
          )}
        </Panel>
        <Panel title="By category" description="What customers reported.">
          {s ? (
            <BarsOrEmpty
              title="Tickets by category"
              data={s.by_category.map((c) => ({ label: c.label, value: c.count }))}
              valueHeader="Tickets"
            />
          ) : (
            <ChartSkeleton />
          )}
        </Panel>
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <Panel title="By priority" description="Resolution time and SLA for tickets raised in the period.">
          {s ? (
            <SimpleTable
              caption="Service level by priority"
              head={["Priority", "Resolved", "Avg. time", "SLA met", "SLA missed"]}
              rows={s.by_priority.map((p) => [
                p.label,
                String(p.resolved),
                hoursText(p.average_hours),
                String(p.sla_met),
                String(p.sla_missed),
              ])}
            />
          ) : (
            <ChartSkeleton />
          )}
        </Panel>
        <Panel title="Ticket triage" description="Suggested category and priority on each ticket (AI or rules).">
          {s ? <TriageSummary triage={s.triage} /> : <ChartSkeleton />}
        </Panel>
      </div>
    </Section>
  );
}

function TriageSummary({ triage }: { triage: ReportOverview["service"]["triage"] }) {
  const items: [string, string][] = [
    ["Tickets with a suggestion", String(triage.triaged)],
    ["Suggested by the AI model", String(triage.by_ai)],
    ["Suggestion applied by an admin", String(triage.applied)],
    ["Category now matches the suggestion", `${triage.agrees_with_final_category} (${rateText(triage.agreement_rate)})`],
    ["Hazard words flagged", String(triage.hazards_flagged)],
  ];
  return (
    <>
      <dl className="divide-y text-sm">
        {items.map(([label, value]) => (
          <div key={label} className="flex justify-between gap-3 py-2">
            <dt className="text-muted-foreground">{label}</dt>
            <dd className="tabular font-medium">{value}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-3 text-xs text-muted-foreground">
        Agreement shows how often staff ended up with the suggested category. It is not accuracy: a wrong suggestion
        that nobody corrected also counts as agreement.
      </p>
    </>
  );
}

function TechniciansSection({ data }: { data: ReportOverview | undefined }) {
  const rows = data?.technicians;
  return (
    <Section title="Technicians" description="Visits scheduled in the period (cancelled visits excluded).">
      <Panel title="Workload">
        {!rows ? (
          <ChartSkeleton />
        ) : rows.length === 0 ? (
          <Empty text="No technicians yet." />
        ) : (
          <SimpleTable
            caption="Technician workload"
            head={["Technician", "Completed", "Needs revisit", "Upcoming", "Booked hours", "Revisit rate", "Open tickets (today)"]}
            rows={rows.map((t) => [
              t.name,
              String(t.completed),
              String(t.needs_revisit),
              String(t.upcoming),
              String(t.booked_hours),
              rateText(t.revisit_rate),
              String(t.open_tickets),
            ])}
          />
        )}
      </Panel>
    </Section>
  );
}

function RecommendationsSection({ data }: { data: ReportOverview | undefined }) {
  const r = data?.recommendations;
  return (
    <Section title="Recommendations" description="Use of the product recommendation wizard in the period.">
      <div className="grid gap-6 lg:grid-cols-3">
        <Panel title="Runs">
          {r ? (
            <dl className="divide-y text-sm">
              {(
                [
                  ["Recommendation runs", String(r.runs)],
                  ["Quote requests", `${r.quote_requests} (${rateText(r.quote_request_rate)})`],
                  ["Leads from the wizard", String(r.leads_from_recommendations)],
                  ["…of which won", String(r.won_from_recommendations)],
                ] as const
              ).map(([label, value]) => (
                <div key={label} className="flex justify-between gap-3 py-2">
                  <dt className="text-muted-foreground">{label}</dt>
                  <dd className="tabular font-medium">{value}</dd>
                </div>
              ))}
            </dl>
          ) : (
            <ChartSkeleton />
          )}
        </Panel>
        <div className="lg:col-span-2">
          <Panel title="By category">
            {!r ? (
              <ChartSkeleton />
            ) : r.by_category.length === 0 ? (
              <Empty text="No recommendation runs in this period." />
            ) : (
              <SimpleTable
                caption="Recommendation runs by category"
                head={["Category", "Runs", "Quote requests"]}
                rows={r.by_category.map((c) => [c.label, String(c.runs), String(c.quote_requests)])}
              />
            )}
          </Panel>
        </div>
      </div>
    </Section>
  );
}

function ForecastSection({ data }: { data: ReportOverview | undefined }) {
  const f = data?.forecast;
  return (
    <Section title="Sales forecast" description="Shown only when there is enough history to test it.">
      <div className="rounded-lg border border-dashed bg-card p-5 text-sm">
        {f ? (
          <>
            <p className="font-medium">{f.available ? "Forecast" : "No forecast yet"}</p>
            <p className="mt-1 text-muted-foreground">{f.message}</p>
            <p className="mt-2 text-xs text-muted-foreground">
              Months with orders: {f.months_with_orders} of {f.months_needed}
            </p>
          </>
        ) : (
          <Skeleton className="h-12 w-full" />
        )}
      </div>
    </Section>
  );
}

// ------------------------------------------------------------------------------- pieces

function BarsOrEmpty({ title, data, valueHeader }: { title: string; data: Datum[]; valueHeader: string }) {
  return data.length === 0 ? <Empty text="Nothing in this period." /> : <BarList title={title} data={data} valueHeader={valueHeader} />;
}

function Empty({ text }: { text: string }) {
  return <p className="py-6 text-center text-sm text-muted-foreground">{text}</p>;
}

function ChartSkeleton() {
  return <Skeleton className="h-[180px] w-full" />;
}

function SimpleTable({ caption, head, rows }: { caption: string; head: string[]; rows: string[][] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead className="border-b text-left text-xs text-muted-foreground">
          <tr>
            {head.map((h, i) => (
              <th key={h} scope="col" className={`py-2 font-medium ${i === 0 ? "" : "text-right"}`}>
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, r) => (
            <tr key={`${row[0]}-${r}`} className="border-b last:border-0">
              {row.map((cell, i) =>
                i === 0 ? (
                  <th key={i} scope="row" className="py-2.5 pr-3 text-left font-medium">
                    {cell}
                  </th>
                ) : (
                  <td key={i} className="tabular py-2.5 pl-3 text-right">
                    {cell}
                  </td>
                ),
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function downloadCsv(report: ReportOverview) {
  const blob = new Blob([monthlyCsv(report)], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `voltline-report-${report.period.start}-to-${report.period.end}.csv`;
  link.click();
  URL.revokeObjectURL(url);
}
