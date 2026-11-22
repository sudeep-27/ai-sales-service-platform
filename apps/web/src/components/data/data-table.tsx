"use client";

import { ArrowDown, ArrowUp, ArrowUpDown, ChevronLeft, ChevronRight } from "lucide-react";

import { EmptyState, ErrorState } from "@/components/feedback/states";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { formatNumber } from "@/lib/format";
import { cn } from "@/lib/utils";

export interface Column<T, K extends string = string> {
  id: string;
  header: string;
  cell: (row: T) => React.ReactNode;
  /** Present when the column can be sorted; the value passed to onSortChange. */
  sortKey?: K;
  align?: "left" | "right";
  /** Hide on narrow screens (e.g. "hidden md:table-cell"). */
  className?: string;
}

export interface SortState<K extends string> {
  key: K;
  dir: "asc" | "desc";
}

interface DataTableProps<T, K extends string> {
  caption: string;
  columns: Column<T, K>[];
  rows: T[] | undefined;
  getRowId: (row: T) => string;
  status: "loading" | "success" | "error";
  error?: Error | null;
  onRetry?: () => void;
  sort?: SortState<K>;
  onSortChange?: (sort: SortState<K>) => void;
  empty: React.ReactNode;
  footer?: React.ReactNode;
  skeletonRows?: number;
}

/**
 * Accessible data table: real <table> semantics, sortable headers announce their
 * state via aria-sort, and loading / empty / error states share one layout.
 * Sorting and paging are delegated to the caller (server-side style).
 */
export function DataTable<T, K extends string>({
  caption,
  columns,
  rows,
  getRowId,
  status,
  error,
  onRetry,
  sort,
  onSortChange,
  empty,
  footer,
  skeletonRows = 6,
}: DataTableProps<T, K>) {
  const showSkeleton = status === "loading" && rows === undefined;
  const showError = status === "error" && rows === undefined;

  return (
    <div className="overflow-hidden rounded-lg border bg-card">
      <div className="overflow-x-auto">
        <table className="w-full min-w-[640px] text-sm" aria-busy={status === "loading"}>
          <caption className="sr-only">{caption}</caption>
          <thead className="border-b bg-secondary/60 text-left text-xs font-medium text-muted-foreground">
            <tr>
              {columns.map((column) => {
                const sorted = sort && column.sortKey === sort.key ? sort.dir : null;
                return (
                  <th
                    key={column.id}
                    scope="col"
                    aria-sort={
                      sorted === "asc" ? "ascending" : sorted === "desc" ? "descending" : undefined
                    }
                    className={cn(
                      "h-10 px-4 font-medium",
                      column.align === "right" && "text-right",
                      column.className,
                    )}
                  >
                    {column.sortKey && onSortChange ? (
                      <button
                        type="button"
                        onClick={() =>
                          onSortChange({
                            key: column.sortKey as K,
                            dir: sorted === "desc" ? "asc" : "desc",
                          })
                        }
                        className={cn(
                          "-mx-1.5 inline-flex items-center gap-1 rounded px-1.5 py-1 hover:bg-accent hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring",
                          sorted && "text-foreground",
                        )}
                      >
                        {column.header}
                        {sorted === "asc" ? (
                          <ArrowUp aria-hidden className="size-3.5" />
                        ) : sorted === "desc" ? (
                          <ArrowDown aria-hidden className="size-3.5" />
                        ) : (
                          <ArrowUpDown aria-hidden className="size-3.5 opacity-50" />
                        )}
                      </button>
                    ) : (
                      column.header
                    )}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody
            className={cn(
              status === "loading" && rows !== undefined && "opacity-60 transition-opacity",
            )}
          >
            {showSkeleton
              ? Array.from({ length: skeletonRows }, (_, i) => (
                  <tr key={i} className="border-b last:border-0">
                    {columns.map((column) => (
                      <td key={column.id} className={cn("h-12 px-4", column.className)}>
                        <Skeleton className="h-4 w-full max-w-32" />
                      </td>
                    ))}
                  </tr>
                ))
              : rows?.map((row) => (
                  <tr
                    key={getRowId(row)}
                    className="border-b transition-colors last:border-0 hover:bg-secondary/50"
                  >
                    {columns.map((column) => (
                      <td
                        key={column.id}
                        className={cn(
                          "h-12 px-4 align-middle",
                          column.align === "right" && "tabular text-right",
                          column.className,
                        )}
                      >
                        {column.cell(row)}
                      </td>
                    ))}
                  </tr>
                ))}
          </tbody>
        </table>
      </div>
      {showError ? (
        <ErrorState
          description={error?.message ?? "The list could not be loaded."}
          onRetry={onRetry}
        />
      ) : null}
      {status === "success" && rows?.length === 0 ? empty : null}
      {footer}
    </div>
  );
}

interface PaginationProps {
  page: number;
  pageSize: number;
  total: number;
  onPageChange: (page: number) => void;
  noun?: string;
}

export function Pagination({
  page,
  pageSize,
  total,
  onPageChange,
  noun = "results",
}: PaginationProps) {
  const lastPage = Math.max(1, Math.ceil(total / pageSize));
  const from = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const to = Math.min(total, page * pageSize);
  return (
    <nav
      aria-label="Pagination"
      className="flex flex-wrap items-center justify-between gap-3 border-t px-4 py-3 text-sm text-muted-foreground"
    >
      <p className="tabular">
        {formatNumber(from)}–{formatNumber(to)} of {formatNumber(total)} {noun}
      </p>
      <div className="flex items-center gap-2">
        <span className="tabular">
          Page {page} of {lastPage}
        </span>
        <Button
          variant="outline"
          size="icon"
          className="size-8"
          disabled={page <= 1}
          onClick={() => onPageChange(page - 1)}
        >
          <ChevronLeft aria-hidden />
          <span className="sr-only">Previous page</span>
        </Button>
        <Button
          variant="outline"
          size="icon"
          className="size-8"
          disabled={page >= lastPage}
          onClick={() => onPageChange(page + 1)}
        >
          <ChevronRight aria-hidden />
          <span className="sr-only">Next page</span>
        </Button>
      </div>
    </nav>
  );
}

export { EmptyState };
