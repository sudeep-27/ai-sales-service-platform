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
import { formatDate, formatMoney } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

import { ordersApi, type OrderListItem } from "../api";
import {
  DEFAULT_ORDER_QUERY,
  ORDER_SORT_LABELS,
  ORDER_STATUS_FILTERS,
  ORDER_STATUS_LABELS,
  PAYMENT_FILTERS,
  PAYMENT_FILTER_LABELS,
  hasActiveOrderFilters,
  parseOrderQuery,
  serializeOrderQuery,
  type OrderQuery,
  type OrderSort,
  type OrderStatusFilter,
  type PaymentFilter,
} from "../query";

const DEBOUNCE_MS = 350;

export function OrdersList() {
  const { user } = useSession();
  if (!can(user, "order:read")) {
    return (
      <>
        <PageHeader
          title="Orders"
          breadcrumbs={[{ label: "Dashboard", href: "/app" }, { label: "Orders" }]}
        />
        <AccessDenied description="Orders are available to admins, sales executives and customers." />
      </>
    );
  }
  return <OrdersListContent />;
}

function OrdersListContent() {
  const { user } = useSession();
  const isCustomer = user.role === "customer";
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const query = useMemo(
    () => parseOrderQuery(new URLSearchParams(searchParams.toString())),
    [searchParams],
  );
  const orders = useAsync(() => ordersApi.list(query), [query]);

  const go = (next: OrderQuery) => {
    const qs = serializeOrderQuery(next);
    router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
  };
  const update = (patch: Partial<OrderQuery>) => go({ ...query, page: 1, ...patch });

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

  const columns: Column<OrderListItem>[] = [
    {
      id: "number",
      header: "Order",
      cell: (o) => (
        <div className="min-w-0">
          <Link
            href={`/app/orders/${o.id}`}
            className="font-mono text-sm font-medium hover:text-primary hover:underline focus-visible:outline-2 focus-visible:outline-ring"
          >
            {o.order_number}
          </Link>
          {o.quotation_number ? (
            <p className="text-xs text-muted-foreground">
              from {o.quotation_number}
              {o.quotation_revision && o.quotation_revision > 1
                ? ` rev ${o.quotation_revision}`
                : ""}
            </p>
          ) : null}
        </div>
      ),
    },
    {
      id: "customer",
      header: "Customer",
      className: isCustomer ? "hidden" : undefined,
      cell: (o) => o.customer_name,
    },
    { id: "status", header: "Status", cell: (o) => <StatusBadge status={o.status} /> },
    { id: "payment", header: "Payment", cell: (o) => <StatusBadge status={o.payment_status} /> },
    {
      id: "created",
      header: "Ordered",
      className: "hidden lg:table-cell",
      cell: (o) => formatDate(o.created_at),
    },
    {
      id: "total",
      header: "Total",
      align: "right",
      className: "hidden md:table-cell",
      cell: (o) => <span className="tabular">{formatMoney(o.grand_total)}</span>,
    },
    {
      id: "due",
      header: "Balance due",
      align: "right",
      cell: (o) => (
        <span
          className={
            o.balance_due === "0.00" ? "tabular text-muted-foreground" : "tabular font-medium"
          }
        >
          {formatMoney(o.balance_due)}
        </span>
      ),
    },
  ];

  return (
    <>
      <PageHeader
        title={isCustomer ? "My orders" : "Orders"}
        description={
          isCustomer
            ? "Orders from quotations you accepted, with payments we have received."
            : "Orders come from accepted quotations. Record payments here once the money is received."
        }
        breadcrumbs={[{ label: "Dashboard", href: "/app" }, { label: "Orders" }]}
      />

      <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <SearchInput
          className="sm:col-span-2"
          label="Search orders"
          placeholder={isCustomer ? "Order number…" : "Order or quotation number, customer, phone…"}
          value={search ?? query.q}
          onChange={setSearch}
        />
        <div>
          <Label htmlFor="order-status" className="sr-only">
            Status
          </Label>
          <Select
            id="order-status"
            value={query.status}
            onChange={(e) => update({ status: e.target.value as OrderStatusFilter })}
          >
            {ORDER_STATUS_FILTERS.map((value) => (
              <option key={value} value={value}>
                {ORDER_STATUS_LABELS[value]}
              </option>
            ))}
          </Select>
        </div>
        <div>
          <Label htmlFor="order-payment" className="sr-only">
            Payment
          </Label>
          <Select
            id="order-payment"
            value={query.payment}
            onChange={(e) => update({ payment: e.target.value as PaymentFilter })}
          >
            {PAYMENT_FILTERS.map((value) => (
              <option key={value} value={value}>
                {PAYMENT_FILTER_LABELS[value]}
              </option>
            ))}
          </Select>
        </div>
        <div>
          <Label htmlFor="order-sort" className="sr-only">
            Sort by
          </Label>
          <Select
            id="order-sort"
            value={query.sort}
            onChange={(e) => update({ sort: e.target.value as OrderSort })}
          >
            {Object.entries(ORDER_SORT_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </Select>
        </div>
      </div>
      {hasActiveOrderFilters(query) ? (
        <div className="mb-4">
          <Button variant="ghost" size="sm" onClick={() => go(DEFAULT_ORDER_QUERY)}>
            Clear filters
          </Button>
        </div>
      ) : null}

      <DataTable
        caption="Orders"
        columns={columns}
        rows={orders.data?.items}
        getRowId={(o) => o.id}
        status={orders.status}
        error={orders.error}
        onRetry={orders.reload}
        empty={
          <EmptyState
            title={hasActiveOrderFilters(query) ? "No orders match" : "No orders yet"}
            description={
              hasActiveOrderFilters(query)
                ? "Try a different status or payment filter."
                : "An order is created when a customer accepts a quotation."
            }
          />
        }
        footer={
          orders.data && orders.data.total > 0 ? (
            <Pagination
              page={orders.data.page}
              pageSize={orders.data.page_size}
              total={orders.data.total}
              onPageChange={(page) => go({ ...query, page })}
              noun="orders"
            />
          ) : null
        }
      />
    </>
  );
}
