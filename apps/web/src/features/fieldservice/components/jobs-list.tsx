"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";

import { PageHeader } from "@/components/app/page-header";
import { DataTable, EmptyState, Pagination, type Column } from "@/components/data/data-table";
import { SearchInput } from "@/components/data/search-input";
import { StatusBadge } from "@/components/domain/status-badge";
import { AccessDenied } from "@/components/feedback/states";
import { Button } from "@/components/ui/button";
import { Label, Select } from "@/components/ui/input";
import { can } from "@/features/session/roles";
import { useSession } from "@/features/session/session-provider";
import { formatWindow, todayInputValue } from "@/lib/format";
import { useAsync } from "@/lib/use-async";
import { useNow } from "@/lib/use-now";

import { visitsApi, type TechnicianOption, type VisitListItem } from "../api";
import {
  DEFAULT_JOBS_QUERY,
  JOB_VIEWS,
  JOB_VIEW_LABELS,
  hasActiveJobFilters,
  parseJobsQuery,
  serializeJobsQuery,
  type JobsQuery,
} from "../query";

const DEBOUNCE_MS = 350;

export function JobsList() {
  const { user } = useSession();
  if (!can(user, "appointment:read") || user.role === "customer") {
    return (
      <>
        <PageHeader
          title="Jobs"
          breadcrumbs={[{ label: "Dashboard", href: "/app" }, { label: "Jobs" }]}
        />
        <AccessDenied description="Jobs are available to admins, sales executives and technicians." />
      </>
    );
  }
  return <JobsListContent />;
}

function JobsListContent() {
  const { user } = useSession();
  const isTechnician = user.role === "technician";
  const canPlan = can(user, "appointment:write");
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const today = todayInputValue(useNow());
  const query = useMemo(
    () => parseJobsQuery(new URLSearchParams(searchParams.toString())),
    [searchParams],
  );
  const jobs = useAsync(() => visitsApi.list(query, today), [query, today]);
  const technicians = useAsync(
    () => (canPlan ? visitsApi.technicians() : Promise.resolve<TechnicianOption[]>([])),
    [canPlan],
  );

  const go = (next: JobsQuery) => {
    const qs = serializeJobsQuery(next);
    router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
  };
  const update = (patch: Partial<JobsQuery>) => go({ ...query, page: 1, ...patch });

  const [search, setSearch] = useState<string | null>(null);
  useEffect(() => {
    if (search === null) return;
    const timer = window.setTimeout(() => {
      go({ ...query, page: 1, q: search });
      setSearch(null);
    }, DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- go() is recreated each render
  }, [search, query]);

  const columns: Column<VisitListItem>[] = [
    {
      id: "when",
      header: "When",
      cell: (v) => (
        <div className="min-w-0">
          <Link
            href={`/app/jobs/${v.id}`}
            className="font-medium hover:text-primary hover:underline focus-visible:outline-2 focus-visible:outline-ring"
          >
            {formatWindow(v.scheduled_start, v.scheduled_end)}
          </Link>
          <p className="font-mono text-xs text-muted-foreground">{v.appointment_number}</p>
        </div>
      ),
    },
    {
      id: "customer",
      header: "Customer and address",
      cell: (v) => (
        <div className="min-w-0">
          <p>{v.customer_name}</p>
          <p className="truncate text-xs text-muted-foreground">{v.site_address}</p>
        </div>
      ),
    },
    {
      id: "crew",
      header: "Crew",
      className: "hidden md:table-cell",
      cell: (v) => v.technicians.map((t) => t.full_name).join(", "),
    },
    {
      id: "order",
      header: "Order",
      className: isTechnician ? "hidden" : "hidden lg:table-cell",
      cell: (v) =>
        v.order_id ? (
          <Link
            href={`/app/orders/${v.order_id}`}
            className="font-mono text-xs hover:text-primary hover:underline"
          >
            {v.order_number}
          </Link>
        ) : (
          "—"
        ),
    },
    { id: "status", header: "Status", cell: (v) => <StatusBadge status={v.status} /> },
  ];

  return (
    <>
      <PageHeader
        title={isTechnician ? "My jobs" : "Jobs"}
        description={
          isTechnician
            ? "Visits you are booked on. Open one to update progress and complete it."
            : "Installation visits. Book a visit from the order page once its stock is reserved."
        }
        breadcrumbs={[{ label: "Dashboard", href: "/app" }, { label: "Jobs" }]}
      />

      <div className="mb-4 flex flex-wrap gap-2" role="group" aria-label="Show">
        {JOB_VIEWS.map((view) => (
          <Button
            key={view}
            size="sm"
            variant={query.view === view ? "default" : "outline"}
            aria-pressed={query.view === view}
            onClick={() => update({ view })}
          >
            {JOB_VIEW_LABELS[view]}
          </Button>
        ))}
      </div>
      <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <SearchInput
          className="sm:col-span-2"
          label="Search jobs"
          placeholder="Job or order number, customer, address…"
          value={search ?? query.q}
          onChange={setSearch}
        />
        {canPlan && technicians.data && technicians.data.length > 0 ? (
          <div>
            <Label htmlFor="job-technician" className="sr-only">
              Technician
            </Label>
            <Select
              id="job-technician"
              value={query.technician}
              onChange={(e) => update({ technician: e.target.value })}
            >
              <option value="">All technicians</option>
              {technicians.data.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.full_name}
                </option>
              ))}
            </Select>
          </div>
        ) : null}
      </div>
      {hasActiveJobFilters(query) ? (
        <div className="mb-4">
          <Button variant="ghost" size="sm" onClick={() => go(DEFAULT_JOBS_QUERY)}>
            Clear filters
          </Button>
        </div>
      ) : null}

      <DataTable
        caption="Jobs"
        columns={columns}
        rows={jobs.data?.items}
        getRowId={(v) => v.id}
        status={jobs.status}
        error={jobs.error}
        onRetry={jobs.reload}
        empty={
          <EmptyState
            title={query.view === "today" ? "No visits today" : "No jobs here"}
            description={
              isTechnician
                ? "New jobs appear here as soon as the office books you on a visit."
                : "Open an order with reserved stock and use “Book installation”."
            }
          />
        }
        footer={
          jobs.data && jobs.data.total > 0 ? (
            <Pagination
              page={jobs.data.page}
              pageSize={jobs.data.page_size}
              total={jobs.data.total}
              onPageChange={(page) => go({ ...query, page })}
              noun="jobs"
            />
          ) : null
        }
      />
    </>
  );
}
