"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Plus } from "lucide-react";

import { PageHeader } from "@/components/app/page-header";
import { DataTable, EmptyState, Pagination, type Column } from "@/components/data/data-table";
import { SearchInput } from "@/components/data/search-input";
import { AccessDenied } from "@/components/feedback/states";
import { StatusBadge } from "@/components/domain/status-badge";
import { Button } from "@/components/ui/button";
import { Checkbox, Select } from "@/components/ui/input";
import { can } from "@/features/session/roles";
import { useSession } from "@/features/session/session-provider";
import { formatMoney, formatNumber, formatRelativeDays } from "@/lib/format";
import { useAsync } from "@/lib/use-async";
import { useNow } from "@/lib/use-now";
import { cn } from "@/lib/utils";

import { useLeadsRepository } from "../leads-provider";
import type { LeadListItem } from "../repository";
import {
  LEAD_STATUSES,
  LEAD_STATUS_LABELS,
  type LeadQuery,
  type LeadSortKey,
  isOverdue,
} from "../types";
import { hasActiveFilters, parseLeadQuery, serializeLeadQuery } from "../url-state";
import { LeadScoreBadge } from "./lead-badges";

const SEARCH_DEBOUNCE_MS = 300;

export function LeadsList() {
  const { user } = useSession();
  if (!can(user, "lead:read")) {
    return (
      <>
        <PageHeader
          title="Leads"
          breadcrumbs={[{ label: "Dashboard", href: "/app" }, { label: "Leads" }]}
        />
        <AccessDenied description="Leads are available to admins and sales executives." />
      </>
    );
  }
  return <LeadsListContent />;
}

function LeadsListContent() {
  const repository = useLeadsRepository();
  const { user } = useSession();
  const router = useRouter();
  const pathname = usePathname();
  const now = useNow();
  const searchParams = useSearchParams();
  const query = useMemo(
    () => parseLeadQuery(new URLSearchParams(searchParams.toString())),
    [searchParams],
  );

  const reps = useAsync(() => repository.reps(), []);
  const categories = useAsync(() => repository.categories(), []);
  const leads = useAsync(() => repository.list(query), [query], repository);

  const update = (patch: Partial<LeadQuery>) => {
    // Any filter change returns to page 1 unless the page itself is changing.
    const next = { ...query, page: 1, ...patch };
    const qs = serializeLeadQuery(next);
    router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
  };

  // Debounced search: typing updates a draft; the URL updates after a short pause.
  const [draft, setDraft] = useState<string | null>(null);
  useEffect(() => {
    if (draft === null) return;
    const timer = window.setTimeout(() => {
      const qs = serializeLeadQuery({ ...query, q: draft, page: 1 });
      router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
      setDraft(null);
    }, SEARCH_DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [draft, query, pathname, router]);

  const columns: Column<LeadListItem, LeadSortKey>[] = [
    {
      id: "lead",
      header: "Lead",
      sortKey: "customerName",
      cell: ({ lead }) => (
        <div className="min-w-0">
          <Link
            href={`/app/leads/${lead.id}`}
            className="font-medium hover:text-primary hover:underline focus-visible:outline-2 focus-visible:outline-ring"
          >
            {lead.customerName}
          </Link>
          <p className="text-xs text-muted-foreground">
            <span className="font-mono">{lead.leadNumber}</span> · {lead.city}
          </p>
        </div>
      ),
    },
    {
      id: "category",
      header: "Interest",
      className: "hidden md:table-cell",
      cell: ({ lead }) => lead.categoryName ?? "—",
    },
    {
      id: "status",
      header: "Status",
      sortKey: "status",
      cell: ({ lead }) => <StatusBadge status={lead.status} />,
    },
    {
      id: "score",
      header: "Score",
      sortKey: "score",
      cell: ({ score, band }) => <LeadScoreBadge score={score} band={band} />,
    },
    {
      id: "owner",
      header: "Owner",
      className: "hidden lg:table-cell",
      cell: ({ lead }) => (
        <span className={cn(lead.assignedTo === null && "text-muted-foreground italic")}>
          {lead.assignedToName ?? "Unassigned"}
        </span>
      ),
    },
    {
      id: "value",
      header: "Est. value",
      sortKey: "estimatedValue",
      align: "right",
      cell: ({ lead }) => formatMoney(lead.estimatedValue),
    },
    {
      id: "followUp",
      header: "Next follow-up",
      sortKey: "nextFollowUpAt",
      cell: ({ lead }) =>
        lead.nextFollowUpAt ? (
          <span
            className={cn("whitespace-nowrap", isOverdue(lead, now) && "font-medium text-danger")}
          >
            {isOverdue(lead, now) ? "Overdue · " : ""}
            {formatRelativeDays(lead.nextFollowUpAt, now)}
          </span>
        ) : (
          <span className="text-muted-foreground">—</span>
        ),
    },
  ];

  const filtersActive = hasActiveFilters(query);

  return (
    <>
      <PageHeader
        title="Leads"
        description="Every enquiry, its owner and the next step — prioritised by a transparent score."
        breadcrumbs={[{ label: "Dashboard", href: "/app" }, { label: "Leads" }]}
        actions={
          can(user, "lead:write") ? (
            <Button asChild>
              <Link href="/app/leads/new">
                <Plus aria-hidden />
                New lead
              </Link>
            </Button>
          ) : null
        }
      />

      <div className="mb-4 flex flex-col gap-3 lg:flex-row lg:items-center">
        <SearchInput
          className="lg:w-72"
          label="Search leads"
          placeholder="Name, phone, city or lead no."
          value={draft ?? query.q}
          onChange={setDraft}
        />
        <div className="grid grid-cols-2 gap-3 sm:flex sm:flex-wrap sm:items-center">
          <Select
            aria-label="Filter by status"
            value={query.status}
            onChange={(e) => update({ status: e.target.value as LeadQuery["status"] })}
            className="sm:w-40"
          >
            <option value="open">Open leads</option>
            <option value="all">All statuses</option>
            {LEAD_STATUSES.map((s) => (
              <option key={s} value={s}>
                {LEAD_STATUS_LABELS[s]}
              </option>
            ))}
          </Select>
          <Select
            aria-label="Filter by interest"
            value={query.category}
            onChange={(e) => update({ category: e.target.value })}
            className="sm:w-40"
          >
            <option value="all">All interests</option>
            {categories.data?.map((c) => (
              <option key={c.slug} value={c.slug}>
                {c.name}
              </option>
            ))}
          </Select>
          <Select
            aria-label="Filter by owner"
            value={query.owner}
            onChange={(e) => update({ owner: e.target.value })}
            className="sm:w-44"
          >
            <option value="all">All owners</option>
            <option value="me">My leads</option>
            <option value="unassigned">Unassigned</option>
            {reps.data
              ?.filter((r) => r.id !== user.id)
              .map((r) => (
                <option key={r.id} value={r.id}>
                  {r.name}
                </option>
              ))}
          </Select>
          <label className="flex items-center gap-2 text-sm">
            <Checkbox
              checked={query.overdueOnly}
              onChange={(e) => update({ overdueOnly: e.target.checked })}
            />
            Overdue only
          </label>
        </div>
        {filtersActive ? (
          <Button
            variant="ghost"
            size="sm"
            className="self-start lg:ml-auto lg:self-center"
            onClick={() => {
              setDraft(null);
              router.replace(pathname, { scroll: false });
            }}
          >
            Clear filters
          </Button>
        ) : null}
      </div>

      <p className="sr-only" aria-live="polite">
        {leads.status === "success" && leads.data
          ? `${formatNumber(leads.data.total)} leads found`
          : ""}
      </p>

      <DataTable
        caption="Leads"
        columns={columns}
        rows={leads.data?.items}
        getRowId={(row) => row.lead.id}
        status={leads.status}
        error={leads.error}
        onRetry={leads.reload}
        sort={{ key: query.sortKey, dir: query.sortDir }}
        onSortChange={(sort) => update({ sortKey: sort.key, sortDir: sort.dir })}
        empty={
          filtersActive ? (
            <EmptyState
              title="No leads match these filters"
              description="Try a different search or clear the filters."
              action={
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => router.replace(pathname, { scroll: false })}
                >
                  Clear filters
                </Button>
              }
            />
          ) : (
            <EmptyState
              title="No open leads"
              description="New enquiries from the website and recommendation wizard will appear here."
              action={
                can(user, "lead:write") ? (
                  <Button asChild size="sm">
                    <Link href="/app/leads/new">Add a lead</Link>
                  </Button>
                ) : undefined
              }
            />
          )
        }
        footer={
          leads.data && leads.data.total > 0 ? (
            <Pagination
              page={leads.data.page}
              pageSize={leads.data.pageSize}
              total={leads.data.total}
              noun="leads"
              onPageChange={(page) => update({ page })}
            />
          ) : null
        }
      />
    </>
  );
}
