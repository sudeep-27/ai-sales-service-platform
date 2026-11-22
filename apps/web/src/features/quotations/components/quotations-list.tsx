"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Plus } from "lucide-react";

import { PageHeader } from "@/components/app/page-header";
import { DataTable, EmptyState, Pagination, type Column } from "@/components/data/data-table";
import { SearchInput } from "@/components/data/search-input";
import { StatusBadge } from "@/components/domain/status-badge";
import { AccessDenied } from "@/components/feedback/states";
import { Button } from "@/components/ui/button";
import { Label, Select } from "@/components/ui/input";
import { can } from "@/features/session/roles";
import { useSession } from "@/features/session/session-provider";
import { formatDate, formatMoney } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

import { quotationsApi, type QuotationListItem } from "../api";
import {
  CUSTOMER_STATUS_FILTERS,
  DEFAULT_QUOTATION_QUERY,
  QUOTATION_STATUS_FILTERS,
  SORT_LABELS,
  STATUS_FILTER_LABELS,
  displayStatus,
  hasActiveQuotationFilters,
  parseQuotationQuery,
  quotationLabel,
  serializeQuotationQuery,
  type QuotationQuery,
  type QuotationSort,
  type QuotationStatusFilter,
} from "../query";

const DEBOUNCE_MS = 350;

export function QuotationsList() {
  const { user } = useSession();
  if (!can(user, "quotation:read")) {
    return (
      <>
        <PageHeader
          title="Quotations"
          breadcrumbs={[{ label: "Dashboard", href: "/app" }, { label: "Quotations" }]}
        />
        <AccessDenied description="Quotations are available to admins, sales executives and customers." />
      </>
    );
  }
  return <QuotationsListContent />;
}

function QuotationsListContent() {
  const { user } = useSession();
  const isCustomer = user.role === "customer";
  const canCreate = can(user, "quotation:write");
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const query = useMemo(
    () => parseQuotationQuery(new URLSearchParams(searchParams.toString())),
    [searchParams],
  );
  const quotations = useAsync(() => quotationsApi.list(query), [query]);

  const go = (next: QuotationQuery) => {
    const qs = serializeQuotationQuery(next);
    router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
  };
  const update = (patch: Partial<QuotationQuery>) => go({ ...query, page: 1, ...patch });

  // The search box updates the URL after a short pause.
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

  const statusOptions = isCustomer ? CUSTOMER_STATUS_FILTERS : QUOTATION_STATUS_FILTERS;

  const columns: Column<QuotationListItem>[] = [
    {
      id: "number",
      header: "Quotation",
      cell: (q) => (
        <div className="min-w-0">
          <Link
            href={`/app/quotations/${q.id}`}
            className="font-mono text-sm font-medium hover:text-primary hover:underline focus-visible:outline-2 focus-visible:outline-ring"
          >
            {quotationLabel(q.quotation_number, q.revision)}
          </Link>
          {!isCustomer && q.lead_number ? (
            <p className="text-xs text-muted-foreground">Lead {q.lead_number}</p>
          ) : null}
        </div>
      ),
    },
    {
      id: "customer",
      header: "Customer",
      className: isCustomer ? "hidden" : undefined,
      cell: (q) => q.customer_name,
    },
    {
      id: "status",
      header: "Status",
      cell: (q) => <StatusBadge status={displayStatus(q.status, q.is_expired)} />,
    },
    {
      id: "valid",
      header: "Valid until",
      className: "hidden md:table-cell",
      cell: (q) => (
        <span className={q.is_expired ? "text-muted-foreground line-through" : undefined}>
          {formatDate(q.valid_until)}
        </span>
      ),
    },
    {
      id: "owner",
      header: "Prepared by",
      className: user.role === "admin" ? "hidden lg:table-cell" : "hidden",
      cell: (q) => q.created_by_name ?? "—",
    },
    {
      id: "created",
      header: "Created",
      className: "hidden lg:table-cell",
      cell: (q) => formatDate(q.created_at),
    },
    {
      id: "total",
      header: "Total (incl. tax)",
      align: "right",
      cell: (q) => <span className="tabular">{formatMoney(q.grand_total)}</span>,
    },
  ];

  return (
    <>
      <PageHeader
        title={isCustomer ? "My quotations" : "Quotations"}
        description={
          isCustomer
            ? "Quotations we have sent you. Open one to accept or decline it."
            : "Prepare, approve and send quotations. Prices and totals are calculated by the server."
        }
        breadcrumbs={[{ label: "Dashboard", href: "/app" }, { label: "Quotations" }]}
        actions={
          canCreate ? (
            <Button asChild>
              <Link href="/app/quotations/new">
                <Plus aria-hidden />
                New quotation
              </Link>
            </Button>
          ) : undefined
        }
      />

      <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <SearchInput
          className="sm:col-span-2"
          label="Search quotations"
          placeholder={isCustomer ? "Quotation number…" : "Number, customer name or phone…"}
          value={search ?? query.q}
          onChange={setSearch}
        />
        <div>
          <Label htmlFor="quote-status" className="sr-only">
            Status
          </Label>
          <Select
            id="quote-status"
            value={query.status}
            onChange={(e) => update({ status: e.target.value as QuotationStatusFilter })}
          >
            {statusOptions.map((value) => (
              <option key={value} value={value}>
                {STATUS_FILTER_LABELS[value]}
              </option>
            ))}
          </Select>
        </div>
        <div>
          <Label htmlFor="quote-sort" className="sr-only">
            Sort by
          </Label>
          <Select
            id="quote-sort"
            value={query.sort}
            onChange={(e) => update({ sort: e.target.value as QuotationSort })}
          >
            {Object.entries(SORT_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </Select>
        </div>
      </div>
      {hasActiveQuotationFilters(query) ? (
        <div className="mb-4 flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
          {query.leadId ? <span>Showing quotations for one lead.</span> : null}
          {query.customerId ? <span>Showing quotations for one customer.</span> : null}
          <Button variant="ghost" size="sm" onClick={() => go(DEFAULT_QUOTATION_QUERY)}>
            Clear filters
          </Button>
        </div>
      ) : null}

      <DataTable
        caption="Quotations"
        columns={columns}
        rows={quotations.data?.items}
        getRowId={(q) => q.id}
        status={quotations.status}
        error={quotations.error}
        onRetry={quotations.reload}
        empty={
          <EmptyState
            title={hasActiveQuotationFilters(query) ? "No quotations match" : "No quotations yet"}
            description={
              hasActiveQuotationFilters(query)
                ? "Try a different status or search."
                : isCustomer
                  ? "Quotations we send you will appear here."
                  : "Create a quotation from a lead or with New quotation."
            }
          />
        }
        footer={
          quotations.data && quotations.data.total > 0 ? (
            <Pagination
              page={quotations.data.page}
              pageSize={quotations.data.page_size}
              total={quotations.data.total}
              onPageChange={(page) => go({ ...query, page })}
              noun="quotations"
            />
          ) : null
        }
      />
    </>
  );
}
