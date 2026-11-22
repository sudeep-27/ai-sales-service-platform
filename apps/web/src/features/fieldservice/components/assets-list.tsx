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
import { formatDate } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

import { assetsApi, type AssetListItem } from "../api";
import {
  DEFAULT_ASSET_QUERY,
  WARRANTY_FILTERS,
  WARRANTY_FILTER_LABELS,
  parseAssetQuery,
  serializeAssetQuery,
  warrantyBadge,
  type AssetQuery,
  type WarrantyFilter,
} from "../query";

const DEBOUNCE_MS = 350;

export function AssetsList() {
  const { user } = useSession();
  if (!can(user, "asset:read")) {
    return (
      <>
        <PageHeader
          title="Installed products"
          breadcrumbs={[{ label: "Dashboard", href: "/app" }, { label: "Installed products" }]}
        />
        <AccessDenied description="Installed products are available to admins, sales executives and customers." />
      </>
    );
  }
  return <AssetsListContent />;
}

function AssetsListContent() {
  const { user } = useSession();
  const isCustomer = user.role === "customer";
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const query = useMemo(
    () => parseAssetQuery(new URLSearchParams(searchParams.toString())),
    [searchParams],
  );
  const assets = useAsync(() => assetsApi.list(query), [query]);

  const go = (next: AssetQuery) => {
    const qs = serializeAssetQuery(next);
    router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
  };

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

  const columns: Column<AssetListItem>[] = [
    {
      id: "product",
      header: "Product",
      cell: (a) => (
        <div className="min-w-0">
          <Link
            href={`/app/assets/${a.id}`}
            className="font-medium hover:text-primary hover:underline focus-visible:outline-2 focus-visible:outline-ring"
          >
            {a.product_name}
          </Link>
          <p className="font-mono text-xs text-muted-foreground">
            {a.sku}
            {a.quantity > 1 ? ` × ${a.quantity}` : ""}
          </p>
        </div>
      ),
    },
    {
      id: "customer",
      header: "Customer",
      className: isCustomer ? "hidden" : undefined,
      cell: (a) => a.customer_name,
    },
    {
      id: "installed",
      header: "Installed",
      className: "hidden md:table-cell",
      cell: (a) => formatDate(a.installed_on),
    },
    {
      id: "warranty",
      header: "Warranty",
      cell: (a) => (
        <div className="space-y-1">
          <StatusBadge status={warrantyBadge(a.warranty_state)} />
          {a.warranty_ends_on ? (
            <p className="text-xs text-muted-foreground">
              {a.warranty_state === "active" ? "until" : "ended"} {formatDate(a.warranty_ends_on)}
            </p>
          ) : null}
        </div>
      ),
    },
    {
      id: "maintenance",
      header: "Next maintenance",
      className: "hidden lg:table-cell",
      cell: (a) => (a.next_maintenance_on ? formatDate(a.next_maintenance_on) : "—"),
    },
  ];

  const filtered = query.q.trim() !== "" || query.warranty !== DEFAULT_ASSET_QUERY.warranty;

  return (
    <>
      <PageHeader
        title={isCustomer ? "My products" : "Installed products"}
        description={
          isCustomer
            ? "Products we installed for you, with their warranty and next maintenance date."
            : "Every product installed at a customer site, with serial numbers, warranties and maintenance."
        }
        breadcrumbs={[
          { label: "Dashboard", href: "/app" },
          { label: isCustomer ? "My products" : "Installed products" },
        ]}
      />
      <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <SearchInput
          className="sm:col-span-2"
          label="Search installed products"
          placeholder={
            isCustomer ? "Product or serial number…" : "Product, SKU, serial, customer or order…"
          }
          value={search ?? query.q}
          onChange={setSearch}
        />
        <div>
          <Label htmlFor="asset-warranty" className="sr-only">
            Warranty
          </Label>
          <Select
            id="asset-warranty"
            value={query.warranty}
            onChange={(e) => go({ ...query, page: 1, warranty: e.target.value as WarrantyFilter })}
          >
            {WARRANTY_FILTERS.map((value) => (
              <option key={value} value={value}>
                {WARRANTY_FILTER_LABELS[value]}
              </option>
            ))}
          </Select>
        </div>
      </div>
      {filtered ? (
        <div className="mb-4">
          <Button variant="ghost" size="sm" onClick={() => go(DEFAULT_ASSET_QUERY)}>
            Clear filters
          </Button>
        </div>
      ) : null}

      <DataTable
        caption="Installed products"
        columns={columns}
        rows={assets.data?.items}
        getRowId={(a) => a.id}
        status={assets.status}
        error={assets.error}
        onRetry={assets.reload}
        empty={
          <EmptyState
            title={filtered ? "Nothing matches" : "No installed products yet"}
            description={
              filtered
                ? "Try a different search or warranty filter."
                : "Products appear here when a technician completes an installation."
            }
          />
        }
        footer={
          assets.data && assets.data.total > 0 ? (
            <Pagination
              page={assets.data.page}
              pageSize={assets.data.page_size}
              total={assets.data.total}
              onPageChange={(page) => go({ ...query, page })}
              noun="products"
            />
          ) : null
        }
      />
    </>
  );
}
