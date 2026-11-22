"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Plus } from "lucide-react";

import { PageHeader } from "@/components/app/page-header";
import { DataTable, EmptyState, Pagination, type Column } from "@/components/data/data-table";
import { SearchInput } from "@/components/data/search-input";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Label, Select } from "@/components/ui/input";
import { can } from "@/features/session/roles";
import { useSession } from "@/features/session/session-provider";
import type { ProductListItem } from "@/lib/api/types";
import { formatMoney } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

import { listCategories, listProducts } from "../api";
import {
  DEFAULT_PRODUCT_QUERY,
  hasActiveProductFilters,
  isValidPrice,
  parseProductQuery,
  serializeProductQuery,
  type ProductQuery,
  type ProductSort,
  type ProductStatus,
  type TriState,
} from "../query";
import { ProductImage } from "./product-image";
import { SpecFilters } from "./spec-filters";
import { StockBadge } from "./stock-badge";

const DEBOUNCE_MS = 350;

const SORT_LABELS: Record<ProductSort, string> = {
  name: "Name (A–Z)",
  "-name": "Name (Z–A)",
  price: "Price (low to high)",
  "-price": "Price (high to low)",
  newest: "Newest first",
  oldest: "Oldest first",
};

const STATUS_LABELS: Record<ProductStatus, string> = {
  published: "Published",
  draft: "Drafts",
  archived: "Archived",
  active: "Published and drafts",
  all: "Everything",
};

export function ProductsList() {
  const { user } = useSession();
  const isManager = can(user, "catalog:manage");
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const query = useMemo(
    () => parseProductQuery(new URLSearchParams(searchParams.toString())),
    [searchParams],
  );

  const categories = useAsync(() => listCategories(), []);
  const products = useAsync(() => listProducts(query), [query]);
  const category = categories.data?.find((c) => c.id === query.categoryId) ?? null;

  const go = (next: ProductQuery) => {
    const qs = serializeProductQuery(next);
    router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
  };
  const update = (patch: Partial<ProductQuery>) => go({ ...query, page: 1, ...patch });

  // Text inputs (search, prices, numeric spec ranges) update the URL after a short pause.
  const [draft, setDraft] = useState<Partial<ProductQuery> | null>(null);
  useEffect(() => {
    if (draft === null) return;
    const timer = window.setTimeout(() => {
      go({ ...query, page: 1, ...draft });
      setDraft(null);
    }, DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- go() is recreated each render
  }, [draft, query]);
  const shown = { ...query, ...draft };
  const priceError =
    !isValidPrice(shown.minPrice) || !isValidPrice(shown.maxPrice)
      ? "Prices must be whole rupees or rupees and paise."
      : shown.minPrice && shown.maxPrice && Number(shown.minPrice) > Number(shown.maxPrice)
        ? "The minimum is above the maximum."
        : null;

  const columns: Column<ProductListItem>[] = [
    {
      id: "product",
      header: "Product",
      cell: (p) => (
        <div className="flex min-w-0 items-center gap-3">
          <ProductImage
            url={p.image?.url}
            alt={p.image?.alt_text ?? p.name}
            className="size-10 shrink-0"
          />
          <div className="min-w-0">
            <Link
              href={`/app/products/${p.id}`}
              className="font-medium hover:text-primary hover:underline focus-visible:outline-2 focus-visible:outline-ring"
            >
              {p.name}
            </Link>
            <p className="text-xs text-muted-foreground">
              <span className="font-mono">{p.sku}</span>
              {p.brand ? ` · ${p.brand}` : ""}
            </p>
          </div>
        </div>
      ),
    },
    {
      id: "category",
      header: "Category",
      className: "hidden md:table-cell",
      cell: (p) => p.category_name,
    },
    {
      id: "status",
      header: "Status",
      className: isManager ? "hidden lg:table-cell" : "hidden",
      cell: (p) =>
        p.archived_at ? (
          <Badge variant="neutral">Archived</Badge>
        ) : p.is_published ? (
          <Badge variant="success">Published</Badge>
        ) : (
          <Badge variant="warning">Draft</Badge>
        ),
    },
    {
      id: "warranty",
      header: "Warranty",
      className: "hidden lg:table-cell",
      cell: (p) => (p.warranty_months ? `${p.warranty_months} months` : "—"),
    },
    {
      id: "stock",
      header: "Availability",
      cell: (p) => (
        <StockBadge inStock={p.in_stock} available={p.available} isLow={p.is_low_stock} />
      ),
    },
    {
      id: "price",
      header: "Price (excl. tax)",
      align: "right",
      cell: (p) => formatMoney(p.current_price),
    },
  ];

  return (
    <>
      <PageHeader
        title="Products"
        description="Solar, CCTV and water purifier products with prices, warranties and availability."
        breadcrumbs={[{ label: "Dashboard", href: "/app" }, { label: "Products" }]}
        actions={
          isManager ? (
            <Button asChild>
              <Link href="/app/products/new">
                <Plus aria-hidden />
                New product
              </Link>
            </Button>
          ) : undefined
        }
      />

      <div className="mb-4 space-y-3">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
          <SearchInput
            className="sm:col-span-2"
            label="Search products"
            placeholder="Name, SKU or brand…"
            value={shown.q}
            onChange={(q) => setDraft({ ...draft, q })}
          />
          <div>
            <Label htmlFor="category" className="sr-only">
              Category
            </Label>
            <Select
              id="category"
              value={query.categoryId ?? ""}
              onChange={(event) => update({ categoryId: event.target.value || null, specs: {} })}
            >
              <option value="">All categories</option>
              {categories.data?.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </Select>
          </div>
          <div>
            <Label htmlFor="in-stock" className="sr-only">
              Availability
            </Label>
            <Select
              id="in-stock"
              value={query.inStock}
              onChange={(e) => update({ inStock: e.target.value as TriState })}
            >
              <option value="any">Any availability</option>
              <option value="yes">Available now</option>
              <option value="no">Out of stock</option>
            </Select>
          </div>
          <div>
            <Label htmlFor="sort" className="sr-only">
              Sort by
            </Label>
            <Select
              id="sort"
              value={query.sort}
              onChange={(e) => update({ sort: e.target.value as ProductSort })}
            >
              {Object.entries(SORT_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </Select>
          </div>
          {isManager ? (
            <div>
              <Label htmlFor="status" className="sr-only">
                Status
              </Label>
              <Select
                id="status"
                value={query.status}
                onChange={(e) => update({ status: e.target.value as ProductStatus })}
              >
                {Object.entries(STATUS_LABELS).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </Select>
            </div>
          ) : null}
        </div>
        <div className="flex flex-wrap items-end gap-3">
          <div className="flex items-end gap-2">
            <div className="w-32 space-y-1">
              <Label htmlFor="min-price" className="text-xs text-muted-foreground">
                Min price (₹)
              </Label>
              <Input
                id="min-price"
                inputMode="decimal"
                value={shown.minPrice}
                aria-invalid={priceError ? true : undefined}
                aria-describedby={priceError ? "price-error" : undefined}
                onChange={(e) => setDraft({ ...draft, minPrice: e.target.value.trim() })}
              />
            </div>
            <div className="w-32 space-y-1">
              <Label htmlFor="max-price" className="text-xs text-muted-foreground">
                Max price (₹)
              </Label>
              <Input
                id="max-price"
                inputMode="decimal"
                value={shown.maxPrice}
                aria-invalid={priceError ? true : undefined}
                aria-describedby={priceError ? "price-error" : undefined}
                onChange={(e) => setDraft({ ...draft, maxPrice: e.target.value.trim() })}
              />
            </div>
          </div>
          <div className="w-48 space-y-1">
            <Label htmlFor="installation" className="text-xs text-muted-foreground">
              Installation
            </Label>
            <Select
              id="installation"
              value={query.installation}
              onChange={(e) => update({ installation: e.target.value as TriState })}
            >
              <option value="any">Any</option>
              <option value="yes">Needs installation</option>
              <option value="no">No installation</option>
            </Select>
          </div>
          {hasActiveProductFilters(query) ? (
            <Button variant="ghost" size="sm" onClick={() => go(DEFAULT_PRODUCT_QUERY)}>
              Clear filters
            </Button>
          ) : null}
        </div>
        {priceError ? (
          <p id="price-error" role="alert" className="text-xs font-medium text-danger">
            {priceError}
          </p>
        ) : null}
        {category ? (
          <SpecFilters
            schema={category.spec_schema}
            values={shown.specs}
            onChange={(key, value) =>
              setDraft({ ...draft, specs: { ...shown.specs, [key]: value } })
            }
          />
        ) : null}
      </div>

      <DataTable
        caption="Products"
        columns={columns}
        rows={products.data?.items}
        getRowId={(p) => p.id}
        status={products.status}
        error={products.error}
        onRetry={products.reload}
        empty={
          <EmptyState
            title="No products match"
            description={
              hasActiveProductFilters(query)
                ? "Try removing a filter."
                : "Products added to the catalogue appear here."
            }
          />
        }
        footer={
          products.data && products.data.total > 0 ? (
            <Pagination
              page={products.data.page}
              pageSize={products.data.page_size}
              total={products.data.total}
              onPageChange={(page) => go({ ...query, page })}
              noun="products"
            />
          ) : null
        }
      />
    </>
  );
}
