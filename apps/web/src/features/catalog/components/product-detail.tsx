"use client";

import { useState } from "react";
import Link from "next/link";
import { Archive, ArchiveRestore, History, IndianRupee, Pencil, Wrench } from "lucide-react";

import { PageHeader } from "@/components/app/page-header";
import { EmptyState, ErrorState } from "@/components/feedback/states";
import { useToast } from "@/components/feedback/toaster";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { can } from "@/features/session/roles";
import { useSession } from "@/features/session/session-provider";
import { ApiError } from "@/lib/api/errors";
import type { ProductDetail as Product, SpecField, SpecValue } from "@/lib/api/types";
import { formatDate, formatDateTime, formatMoney, formatNumber } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

import { getProduct, priceHistory, setArchived } from "../api";
import { PriceDialog } from "./price-dialog";
import { ProductImage } from "./product-image";
import { StockBadge } from "./stock-badge";

export function formatSpec(field: SpecField | undefined, value: SpecValue): string {
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "number") {
    const text = Number.isInteger(value) ? formatNumber(value) : String(value);
    return field?.unit ? `${text} ${field.unit}` : text;
  }
  return value;
}

export function ProductDetail({ productId }: { productId: string }) {
  const result = useAsync(() => getProduct(productId), [productId]);

  if (result.status === "error" && !result.data) {
    const notFound = result.error instanceof ApiError && result.error.status === 404;
    return (
      <>
        <PageHeader
          title="Product"
          breadcrumbs={[{ label: "Products", href: "/app/products" }, { label: "Not found" }]}
        />
        <div className="rounded-lg border bg-card">
          {notFound ? (
            <EmptyState
              title="Product not found"
              description="It may have been archived, or it is a draft you cannot see."
              action={
                <Button asChild variant="outline">
                  <Link href="/app/products">Back to products</Link>
                </Button>
              }
            />
          ) : (
            <ErrorState description={result.error?.message} onRetry={result.reload} />
          )}
        </div>
      </>
    );
  }
  if (!result.data) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-8 w-72" />
        <div className="grid gap-4 lg:grid-cols-3">
          <Skeleton className="h-72 lg:col-span-2" />
          <Skeleton className="h-72" />
        </div>
      </div>
    );
  }
  return <ProductView product={result.data} reload={result.reload} />;
}

function ProductView({ product, reload }: { product: Product; reload: () => void }) {
  const { user } = useSession();
  const toast = useToast();
  const isManager = can(user, "catalog:manage");
  const [priceOpen, setPriceOpen] = useState(false);
  const [archiveOpen, setArchiveOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const schema = product.category.spec_schema;
  const specEntries = Object.entries(product.specifications);
  const [hero, ...thumbs] = product.images;

  const toggleArchive = async () => {
    setBusy(true);
    try {
      await setArchived(product.id, product.archived_at === null);
      toast.success(product.archived_at ? "Product restored" : "Product archived");
      setArchiveOpen(false);
      reload();
    } catch (error) {
      toast.error(
        "Could not change the product",
        error instanceof Error ? error.message : undefined,
      );
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <PageHeader
        title={product.name}
        breadcrumbs={[{ label: "Products", href: "/app/products" }, { label: product.sku }]}
        meta={
          product.archived_at ? (
            <Badge variant="neutral">Archived</Badge>
          ) : product.is_published ? (
            <Badge variant="success">Published</Badge>
          ) : (
            <Badge variant="warning">Draft</Badge>
          )
        }
        description={`${product.category.name} · SKU ${product.sku}${product.brand ? ` · ${product.brand}` : ""}${product.model ? ` ${product.model}` : ""}`}
        actions={
          isManager ? (
            <>
              <Button
                variant="outline"
                onClick={() => setPriceOpen(true)}
                disabled={product.archived_at !== null}
              >
                <IndianRupee aria-hidden />
                Change price
              </Button>
              <Button variant="outline" asChild>
                <Link href={`/app/products/${product.id}/edit`}>
                  <Pencil aria-hidden />
                  Edit
                </Link>
              </Button>
              <Button variant="ghost" onClick={() => setArchiveOpen(true)}>
                {product.archived_at ? <ArchiveRestore aria-hidden /> : <Archive aria-hidden />}
                {product.archived_at ? "Restore" : "Archive"}
              </Button>
            </>
          ) : undefined
        }
      />

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <Card>
            <CardContent className="grid gap-5 sm:grid-cols-[minmax(0,14rem)_1fr]">
              <div className="space-y-2">
                <ProductImage
                  url={hero?.url}
                  alt={hero?.alt_text ?? product.name}
                  className="aspect-square w-full"
                />
                {thumbs.length > 0 ? (
                  <ul className="grid grid-cols-4 gap-2" aria-label="More photos">
                    {thumbs.map((image) => (
                      <li key={image.id}>
                        <a
                          href={image.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="block focus-visible:outline-2 focus-visible:outline-ring"
                        >
                          <ProductImage
                            url={image.url}
                            alt={image.alt_text}
                            className="aspect-square w-full"
                          />
                        </a>
                      </li>
                    ))}
                  </ul>
                ) : null}
              </div>
              <div className="space-y-4">
                <div>
                  <p className="tabular text-2xl font-semibold">
                    {formatMoney(product.current_price)}
                  </p>
                  <p className="text-sm text-muted-foreground">
                    + {product.tax_rate}% tax · per {product.unit_of_measure}
                  </p>
                </div>
                <dl className="grid grid-cols-2 gap-3 text-sm">
                  <div>
                    <dt className="text-muted-foreground">Warranty</dt>
                    <dd className="font-medium">
                      {product.warranty_months ? `${product.warranty_months} months` : "None"}
                    </dd>
                  </div>
                  {product.maintenance_interval_months ? (
                    <div className="col-span-2">
                      <dt className="text-muted-foreground">Routine maintenance</dt>
                      <dd>
                        Every {product.maintenance_interval_months} months:{" "}
                        {product.maintenance_task}
                      </dd>
                    </div>
                  ) : null}
                  <div>
                    <dt className="text-muted-foreground">Availability</dt>
                    <dd>
                      <StockBadge
                        inStock={product.in_stock}
                        available={product.stock?.available}
                        isLow={product.stock?.is_low}
                      />
                    </dd>
                  </div>
                </dl>
                {product.description ? (
                  <p className="text-sm whitespace-pre-line">{product.description}</p>
                ) : null}
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Specifications</CardTitle>
            </CardHeader>
            <CardContent>
              {specEntries.length === 0 ? (
                <p className="text-sm text-muted-foreground">No specifications recorded.</p>
              ) : (
                <dl className="divide-y text-sm">
                  {schema
                    .filter((field) => product.specifications[field.key] !== undefined)
                    .map((field) => (
                      <div key={field.key} className="flex justify-between gap-4 py-2">
                        <dt className="text-muted-foreground">{field.label}</dt>
                        <dd className="text-right font-medium">
                          {formatSpec(field, product.specifications[field.key]!)}
                        </dd>
                      </div>
                    ))}
                </dl>
              )}
            </CardContent>
          </Card>
        </div>

        <div className="space-y-4">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Wrench aria-hidden className="size-4 text-muted-foreground" />
                Installation
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-sm">
              {product.installation_required ? (
                <>
                  <p>
                    Professional installation required ·{" "}
                    <span className="font-medium">
                      {Number(product.installation_charge) > 0
                        ? `${formatMoney(product.installation_charge)} + tax`
                        : "included"}
                    </span>
                  </p>
                  {product.installation_notes ? (
                    <p className="whitespace-pre-line text-muted-foreground">
                      {product.installation_notes}
                    </p>
                  ) : null}
                </>
              ) : (
                <p className="text-muted-foreground">No installation needed.</p>
              )}
            </CardContent>
          </Card>

          {product.stock ? (
            <Card>
              <CardHeader>
                <CardTitle>Stock</CardTitle>
              </CardHeader>
              <CardContent className="space-y-3 text-sm">
                <dl className="grid grid-cols-3 gap-2 text-center">
                  {[
                    ["On hand", product.stock.on_hand],
                    ["Reserved", product.stock.reserved],
                    ["Available", product.stock.available],
                  ].map(([label, value]) => (
                    <div key={label} className="rounded-md bg-secondary/60 p-2">
                      <dt className="text-xs text-muted-foreground">{label}</dt>
                      <dd className="tabular text-lg font-semibold">
                        {formatNumber(Number(value))}
                      </dd>
                    </div>
                  ))}
                </dl>
                <p className="text-muted-foreground">
                  {product.low_stock_threshold > 0
                    ? `Low-stock alert at ${formatNumber(product.low_stock_threshold)} available.`
                    : "No low-stock alert set."}
                </p>
                <Button asChild variant="outline" size="sm" className="w-full">
                  <Link href={`/app/inventory?view=movements&product=${product.id}`}>
                    <History aria-hidden />
                    Stock history
                  </Link>
                </Button>
              </CardContent>
            </Card>
          ) : null}

          {isManager ? <PriceHistoryCard productId={product.id} version={product.version} /> : null}
          <p className="px-1 text-xs text-muted-foreground">
            Last updated {formatDateTime(product.updated_at)}
          </p>
        </div>
      </div>

      {isManager ? (
        <>
          <PriceDialog
            key={product.version}
            product={product}
            open={priceOpen}
            onOpenChange={setPriceOpen}
            onSaved={reload}
          />
          <Dialog
            open={archiveOpen}
            onOpenChange={setArchiveOpen}
            title={product.archived_at ? "Restore this product?" : "Archive this product?"}
            description={
              product.archived_at
                ? "It returns as a draft; publish it again from Edit when ready."
                : "It disappears from the public catalogue and cannot be added to new quotations. Existing quotations and orders keep their copy."
            }
            footer={
              <>
                <Button variant="outline" onClick={() => setArchiveOpen(false)}>
                  Cancel
                </Button>
                <Button
                  variant={product.archived_at ? "default" : "destructive"}
                  onClick={toggleArchive}
                  disabled={busy}
                >
                  {product.archived_at ? "Restore" : "Archive"}
                </Button>
              </>
            }
          />
        </>
      ) : null}
    </>
  );
}

function PriceHistoryCard({ productId, version }: { productId: string; version: number }) {
  const history = useAsync(() => priceHistory(productId), [productId, version]);
  return (
    <Card>
      <CardHeader>
        <CardTitle>Price history</CardTitle>
      </CardHeader>
      <CardContent>
        {history.status === "error" && !history.data ? (
          <p role="alert" className="text-sm text-danger">
            Could not load the price history.
          </p>
        ) : !history.data ? (
          <Skeleton className="h-20 w-full" />
        ) : (
          <ol className="space-y-2 text-sm">
            {history.data.map((point, index) => (
              <li key={`${point.effective_from}-${index}`} className="flex justify-between gap-3">
                <span>
                  <span className="tabular font-medium">{formatMoney(point.price)}</span>
                  <span className="text-muted-foreground"> + {point.tax_rate}%</span>
                </span>
                <span className="text-right text-xs text-muted-foreground">
                  {formatDate(point.effective_from)}
                  {point.changed_by_name ? ` · ${point.changed_by_name}` : ""}
                </span>
              </li>
            ))}
          </ol>
        )}
      </CardContent>
    </Card>
  );
}
