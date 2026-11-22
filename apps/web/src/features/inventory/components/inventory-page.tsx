"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { PackageMinus, PackagePlus, SlidersHorizontal, X } from "lucide-react";

import { PageHeader } from "@/components/app/page-header";
import { DataTable, EmptyState, Pagination, type Column } from "@/components/data/data-table";
import { SearchInput } from "@/components/data/search-input";
import { AccessDenied } from "@/components/feedback/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Label, Select } from "@/components/ui/input";
import { can } from "@/features/session/roles";
import { useSession } from "@/features/session/session-provider";
import type { MovementType, StockMovement, StockRow } from "@/lib/api/types";
import { formatDateTime, formatNumber } from "@/lib/format";
import { useAsync } from "@/lib/use-async";
import { cn } from "@/lib/utils";

import { MOVEMENT_LABELS, listLocations, listMovements, listStock } from "../api";
import {
  MOVEMENT_TYPES,
  parseInventoryState,
  serializeInventoryState,
  type InventoryState,
  type StockSort,
  type StockStatus,
} from "../query";
import { StockChangeDialog, type StockTarget } from "./stock-change-dialog";

const STATUS_TABS: { value: StockStatus; label: string }[] = [
  { value: "all", label: "All" },
  { value: "low", label: "Low stock" },
  { value: "out", label: "Out of stock" },
];

export function InventoryPage() {
  const { user } = useSession();
  if (!can(user, "inventory:read")) {
    return (
      <>
        <PageHeader
          title="Inventory"
          breadcrumbs={[{ label: "Dashboard", href: "/app" }, { label: "Inventory" }]}
        />
        <AccessDenied description="Inventory is available to staff." />
      </>
    );
  }
  return <InventoryContent />;
}

function InventoryContent() {
  const { user } = useSession();
  const canManage = can(user, "inventory:manage");
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const state = useMemo(
    () => parseInventoryState(new URLSearchParams(searchParams.toString())),
    [searchParams],
  );
  const go = (next: InventoryState) => {
    const qs = serializeInventoryState(next);
    router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
  };
  const locations = useAsync(() => listLocations(), []);

  return (
    <>
      <PageHeader
        title="Inventory"
        description="Stock on hand, reserved for orders and available, with a full history of every change."
        breadcrumbs={[{ label: "Dashboard", href: "/app" }, { label: "Inventory" }]}
      />
      <div
        role="tablist"
        aria-label="Inventory views"
        className="mb-4 inline-flex rounded-lg border bg-card p-1"
      >
        {(["stock", "movements"] as const).map((view) => (
          <button
            key={view}
            role="tab"
            type="button"
            aria-selected={state.view === view}
            onClick={() =>
              go({
                ...state,
                view,
                movements: { ...state.movements, page: 1 },
                stock: { ...state.stock, page: 1 },
              })
            }
            className={cn(
              "rounded-md px-3 py-1.5 text-sm font-medium focus-visible:outline-2 focus-visible:outline-ring",
              state.view === view
                ? "bg-primary/10 text-primary"
                : "text-muted-foreground hover:text-foreground",
            )}
          >
            {view === "stock" ? "Stock levels" : "Movement history"}
          </button>
        ))}
      </div>
      {state.view === "stock" ? (
        <StockView state={state} go={go} canManage={canManage} locations={locations.data ?? []} />
      ) : (
        <MovementsView state={state} go={go} />
      )}
    </>
  );
}

function StockView({
  state,
  go,
  canManage,
  locations,
}: {
  state: InventoryState;
  go: (next: InventoryState) => void;
  canManage: boolean;
  locations: { id: string; name: string; type: "warehouse" | "van" }[];
}) {
  const stock = useAsync(() => listStock(state.stock), [state.stock]);
  const [dialog, setDialog] = useState<{
    kind: "receipt" | "adjustment";
    target: StockTarget;
  } | null>(null);
  const [draft, setDraft] = useState<string | null>(null);
  const locationName = (id: string) =>
    locations.find((l) => l.id === id)?.name ?? "Unknown location";

  useEffect(() => {
    if (draft === null) return;
    const timer = window.setTimeout(() => {
      go({ ...state, stock: { ...state.stock, q: draft, page: 1 } });
      setDraft(null);
    }, 300);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- go() is recreated each render
  }, [draft, state]);

  const updateStock = (patch: Partial<InventoryState["stock"]>) =>
    go({ ...state, stock: { ...state.stock, page: 1, ...patch } });

  const target = (row: StockRow): StockTarget => ({
    productId: row.product_id,
    name: row.name,
    sku: row.sku,
    availableByLocation: Object.fromEntries(row.locations.map((l) => [l.location_id, l.available])),
  });

  const columns: Column<StockRow>[] = [
    {
      id: "product",
      header: "Product",
      cell: (row) => (
        <div className="min-w-0">
          <Link
            href={`/app/products/${row.product_id}`}
            className="font-medium hover:text-primary hover:underline focus-visible:outline-2 focus-visible:outline-ring"
          >
            {row.name}
          </Link>
          <p className="text-xs text-muted-foreground">
            <span className="font-mono">{row.sku}</span> · {row.category_name}
          </p>
        </div>
      ),
    },
    {
      id: "locations",
      header: "By location",
      className: "hidden lg:table-cell",
      cell: (row) =>
        row.locations.length === 0 ? (
          <span className="text-muted-foreground">No stock recorded</span>
        ) : (
          <ul className="space-y-0.5 text-xs">
            {row.locations.map((level) => (
              <li key={level.location_id}>
                {locationName(level.location_id)}:{" "}
                <span className="tabular font-medium">{formatNumber(level.available)}</span>
                {level.reserved > 0 ? (
                  <span className="text-muted-foreground">
                    {" "}
                    ({formatNumber(level.reserved)} reserved)
                  </span>
                ) : null}
              </li>
            ))}
          </ul>
        ),
    },
    {
      id: "on_hand",
      header: "On hand",
      align: "right",
      className: "hidden sm:table-cell",
      cell: (row) => formatNumber(row.on_hand),
    },
    {
      id: "reserved",
      header: "Reserved",
      align: "right",
      className: "hidden sm:table-cell",
      cell: (row) => formatNumber(row.reserved),
    },
    {
      id: "available",
      header: "Available",
      align: "right",
      cell: (row) => (
        <span className="inline-flex items-center gap-2">
          {row.is_out ? (
            <Badge variant="danger">Out</Badge>
          ) : row.is_low ? (
            <Badge variant="warning">Low</Badge>
          ) : null}
          <span className="tabular font-medium">{formatNumber(row.available)}</span>
        </span>
      ),
    },
    {
      id: "threshold",
      header: "Alert at",
      align: "right",
      className: "hidden md:table-cell",
      cell: (row) => (row.low_stock_threshold > 0 ? formatNumber(row.low_stock_threshold) : "—"),
    },
    {
      id: "actions",
      header: "Actions",
      align: "right",
      className: canManage ? undefined : "hidden",
      cell: (row) => (
        <div className="flex justify-end gap-1">
          <Button
            variant="ghost"
            size="sm"
            disabled={locations.length === 0}
            onClick={() => setDialog({ kind: "receipt", target: target(row) })}
          >
            <PackagePlus aria-hidden />
            <span className="sr-only sm:not-sr-only">Receive</span>
          </Button>
          <Button
            variant="ghost"
            size="sm"
            disabled={locations.length === 0}
            onClick={() => setDialog({ kind: "adjustment", target: target(row) })}
          >
            <SlidersHorizontal aria-hidden />
            <span className="sr-only sm:not-sr-only">Adjust</span>
          </Button>
          <Button variant="ghost" size="sm" asChild>
            <Link href={`/app/inventory?view=movements&product=${row.product_id}`}>
              <PackageMinus aria-hidden />
              <span className="sr-only sm:not-sr-only">History</span>
            </Link>
          </Button>
        </div>
      ),
    },
  ];

  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div
          role="group"
          aria-label="Stock status"
          className="inline-flex rounded-md border bg-card p-0.5"
        >
          {STATUS_TABS.map((tab) => (
            <button
              key={tab.value}
              type="button"
              aria-pressed={state.stock.status === tab.value}
              onClick={() => updateStock({ status: tab.value })}
              className={cn(
                "rounded px-2.5 py-1 text-sm focus-visible:outline-2 focus-visible:outline-ring",
                state.stock.status === tab.value
                  ? "bg-secondary font-medium"
                  : "text-muted-foreground hover:text-foreground",
              )}
            >
              {tab.label}
            </button>
          ))}
        </div>
        <SearchInput
          className="w-full max-w-xs"
          label="Search stock"
          placeholder="Name or SKU…"
          value={draft ?? state.stock.q}
          onChange={setDraft}
        />
        <div className="w-52">
          <Label htmlFor="stock-sort" className="sr-only">
            Sort by
          </Label>
          <Select
            id="stock-sort"
            value={state.stock.sort}
            onChange={(e) => updateStock({ sort: e.target.value as StockSort })}
          >
            <option value="name">Name (A–Z)</option>
            <option value="-name">Name (Z–A)</option>
            <option value="sku">SKU</option>
            <option value="available">Least available first</option>
            <option value="-available">Most available first</option>
          </Select>
        </div>
      </div>
      <DataTable
        caption="Stock levels"
        columns={columns}
        rows={stock.data?.items}
        getRowId={(row) => row.product_id}
        status={stock.status}
        error={stock.error}
        onRetry={stock.reload}
        empty={
          <EmptyState
            title={state.stock.status === "low" ? "Nothing is running low" : "No stock items match"}
            description={
              state.stock.status === "low"
                ? "Products reach this list when availability falls to their alert level."
                : "Try another search."
            }
          />
        }
        footer={
          stock.data && stock.data.total > 0 ? (
            <Pagination
              page={stock.data.page}
              pageSize={stock.data.page_size}
              total={stock.data.total}
              onPageChange={(page) => go({ ...state, stock: { ...state.stock, page } })}
              noun="products"
            />
          ) : null
        }
      />
      {dialog ? (
        <StockChangeDialog
          kind={dialog.kind}
          target={dialog.target}
          locations={locations}
          onClose={() => setDialog(null)}
          onSaved={() => {
            setDialog(null);
            stock.reload();
          }}
        />
      ) : null}
    </>
  );
}

function MovementsView({
  state,
  go,
}: {
  state: InventoryState;
  go: (next: InventoryState) => void;
}) {
  const movements = useAsync(() => listMovements(state.movements), [state.movements]);
  const productLabel =
    movements.data?.items[0] && state.movements.productId
      ? `${movements.data.items[0].product_name} (${movements.data.items[0].sku})`
      : null;

  const columns: Column<StockMovement>[] = [
    {
      id: "when",
      header: "When",
      cell: (m) => <span className="whitespace-nowrap">{formatDateTime(m.created_at)}</span>,
    },
    {
      id: "product",
      header: "Product",
      cell: (m) => (
        <Link
          href={`/app/products/${m.product_id}`}
          className="hover:text-primary hover:underline focus-visible:outline-2 focus-visible:outline-ring"
        >
          <span className="font-mono text-xs">{m.sku}</span>{" "}
          <span className="hidden md:inline">· {m.product_name}</span>
        </Link>
      ),
    },
    { id: "type", header: "Change", cell: (m) => MOVEMENT_LABELS[m.movement_type] },
    {
      id: "quantity",
      header: "Units",
      align: "right",
      cell: (m) => (
        <span
          className={cn("tabular font-medium", m.quantity > 0 ? "text-success" : "text-danger")}
        >
          {m.quantity > 0 ? "+" : "−"}
          {formatNumber(Math.abs(m.quantity))}
        </span>
      ),
    },
    {
      id: "after",
      header: "On hand / reserved after",
      align: "right",
      className: "hidden md:table-cell",
      cell: (m) => `${formatNumber(m.on_hand_after)} / ${formatNumber(m.reserved_after)}`,
    },
    {
      id: "location",
      header: "Location",
      className: "hidden lg:table-cell",
      cell: (m) => m.location_name,
    },
    {
      id: "why",
      header: "Reason / by",
      className: "hidden lg:table-cell",
      cell: (m) => (
        <span className="text-xs">
          {m.reason ?? (m.reference_type === "order_item" ? "Order" : "—")}
          <span className="text-muted-foreground"> · {m.created_by_name ?? "System"}</span>
        </span>
      ),
    },
  ];

  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        {state.movements.productId ? (
          <Badge variant="info" className="gap-1.5 py-1">
            Showing {productLabel ?? "one product"}
            <button
              type="button"
              onClick={() =>
                go({ ...state, movements: { ...state.movements, productId: null, page: 1 } })
              }
              className="rounded focus-visible:outline-2 focus-visible:outline-ring"
            >
              <X aria-hidden className="size-3" />
              <span className="sr-only">Show all products</span>
            </button>
          </Badge>
        ) : null}
        <div className="w-56">
          <Label htmlFor="movement-type" className="sr-only">
            Type of change
          </Label>
          <Select
            id="movement-type"
            value={state.movements.type}
            onChange={(e) =>
              go({
                ...state,
                movements: {
                  ...state.movements,
                  type: e.target.value as MovementType | "all",
                  page: 1,
                },
              })
            }
          >
            <option value="all">All changes</option>
            {MOVEMENT_TYPES.map((type) => (
              <option key={type} value={type}>
                {MOVEMENT_LABELS[type]}
              </option>
            ))}
          </Select>
        </div>
      </div>
      <DataTable
        caption="Stock movement history"
        columns={columns}
        rows={movements.data?.items}
        getRowId={(m) => m.id}
        status={movements.status}
        error={movements.error}
        onRetry={movements.reload}
        empty={
          <EmptyState
            title="No stock changes yet"
            description="Receipts, adjustments and order reservations appear here."
          />
        }
        footer={
          movements.data && movements.data.total > 0 ? (
            <Pagination
              page={movements.data.page}
              pageSize={movements.data.page_size}
              total={movements.data.total}
              onPageChange={(page) => go({ ...state, movements: { ...state.movements, page } })}
              noun="changes"
            />
          ) : null
        }
      />
    </>
  );
}
