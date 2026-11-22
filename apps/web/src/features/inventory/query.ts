/** Inventory page state kept in the URL: view, filters, sorting and paging. */
import type { MovementType } from "@/lib/api/types";

export const STOCK_STATUSES = ["all", "low", "out"] as const;
export type StockStatus = (typeof STOCK_STATUSES)[number];
export const STOCK_SORTS = ["name", "-name", "available", "-available", "sku"] as const;
export type StockSort = (typeof STOCK_SORTS)[number];
export const MOVEMENT_TYPES = [
  "receipt",
  "adjustment",
  "reservation",
  "release",
  "issue",
] as const satisfies readonly MovementType[];

export interface StockQuery {
  q: string;
  status: StockStatus;
  sort: StockSort;
  page: number;
  pageSize: number;
}

export interface MovementQuery {
  productId: string | null;
  type: MovementType | "all";
  page: number;
  pageSize: number;
}

export interface InventoryState {
  view: "stock" | "movements";
  stock: StockQuery;
  movements: MovementQuery;
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const PAGE_SIZE = 25;

function pick<T extends string>(list: readonly T[], value: string | null, fallback: T): T {
  return value !== null && (list as readonly string[]).includes(value) ? (value as T) : fallback;
}

function pageOf(value: string | null): number {
  const page = Number.parseInt(value ?? "", 10);
  return Number.isFinite(page) && page > 0 && page <= 10_000 ? page : 1;
}

export function parseInventoryState(params: URLSearchParams): InventoryState {
  const product = params.get("product");
  const productId = product && UUID.test(product) ? product : null;
  // A product link (e.g. from a low-stock alert) opens that product's history.
  const view = params.get("view") === "movements" || productId ? "movements" : "stock";
  return {
    view,
    stock: {
      q: (params.get("q") ?? "").slice(0, 100),
      status: pick(STOCK_STATUSES, params.get("status"), "all"),
      sort: pick(STOCK_SORTS, params.get("sort"), "name"),
      page: view === "stock" ? pageOf(params.get("page")) : 1,
      pageSize: PAGE_SIZE,
    },
    movements: {
      productId,
      type: pick([...MOVEMENT_TYPES, "all"] as const, params.get("type"), "all"),
      page: view === "movements" ? pageOf(params.get("page")) : 1,
      pageSize: PAGE_SIZE,
    },
  };
}

export function serializeInventoryState(state: InventoryState): string {
  const params = new URLSearchParams();
  if (state.view === "movements") {
    params.set("view", "movements");
    if (state.movements.productId) params.set("product", state.movements.productId);
    if (state.movements.type !== "all") params.set("type", state.movements.type);
    if (state.movements.page > 1) params.set("page", String(state.movements.page));
  } else {
    if (state.stock.q.trim()) params.set("q", state.stock.q.trim());
    if (state.stock.status !== "all") params.set("status", state.stock.status);
    if (state.stock.sort !== "name") params.set("sort", state.stock.sort);
    if (state.stock.page > 1) params.set("page", String(state.stock.page));
  }
  return params.toString();
}

export interface StockChangeDraft {
  locationId: string;
  quantity: string;
  reason: string;
}

/**
 * Validate a receipt (positive quantity, optional reason) or an adjustment (non-zero
 * signed quantity, reason required). The API checks again, including available stock.
 */
export function validateStockChange(
  kind: "receipt" | "adjustment",
  draft: StockChangeDraft,
): Partial<Record<keyof StockChangeDraft, string>> {
  const errors: Partial<Record<keyof StockChangeDraft, string>> = {};
  if (!draft.locationId) errors.locationId = "Choose a location.";
  const text = draft.quantity.trim();
  const pattern = kind === "receipt" ? /^\d{1,6}$/ : /^-?\d{1,6}$/;
  const quantity = Number(text);
  if (!pattern.test(text) || quantity === 0 || Math.abs(quantity) > 100_000) {
    errors.quantity =
      kind === "receipt"
        ? "Enter how many units arrived (1–100,000)."
        : "Enter a whole number: positive to add, negative to remove (not 0).";
  }
  const reason = draft.reason.trim();
  if (kind === "adjustment" && reason.length < 3)
    errors.reason = "Explain the adjustment (at least 3 characters).";
  if (reason.length > 300) errors.reason = "Keep the reason under 300 characters.";
  if (kind === "receipt" && reason.length > 0 && reason.length < 3)
    errors.reason = "Use at least 3 characters, or leave it empty.";
  return errors;
}
