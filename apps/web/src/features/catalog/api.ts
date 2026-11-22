/** Catalogue API calls. Components use these functions, never `fetch` directly. */
import { apiRequest } from "@/lib/api/client";
import type {
  Category,
  OffsetPage,
  PricePoint,
  Product,
  ProductDetail,
  ProductListItem,
  SpecField,
} from "@/lib/api/types";

import { toApiParams, type ProductQuery } from "./query";

export function listProducts(
  query: ProductQuery,
  signal?: AbortSignal,
): Promise<OffsetPage<ProductListItem>> {
  return apiRequest(`/api/v1/catalog/products?${toApiParams(query).toString()}`, { signal });
}

/** Lightweight search used by pickers (e.g. the stock dialogs). */
export function searchProducts(q: string): Promise<OffsetPage<ProductListItem>> {
  const params = new URLSearchParams({ q, page_size: "10", status: "active" });
  return apiRequest(`/api/v1/catalog/products?${params.toString()}`);
}

export function getProduct(ref: string): Promise<ProductDetail> {
  return apiRequest(`/api/v1/catalog/products/${encodeURIComponent(ref)}`);
}

export function listCategories(includeInactive = false): Promise<Category[]> {
  return apiRequest(`/api/v1/catalog/categories${includeInactive ? "?include_inactive=true" : ""}`);
}

export interface CategoryInput {
  name: string;
  slug?: string;
  description: string | null;
  spec_schema: SpecField[];
  sort_order: number;
  is_active?: boolean;
}

export function createCategory(input: CategoryInput): Promise<Category> {
  return apiRequest("/api/v1/catalog/categories", { method: "POST", json: input });
}

export function updateCategory(id: string, input: Partial<CategoryInput>): Promise<Category> {
  const body = { ...input };
  delete body.slug; // the slug is permanent once created
  return apiRequest(`/api/v1/catalog/categories/${encodeURIComponent(id)}`, {
    method: "PATCH",
    json: body,
  });
}

export function createProduct(payload: Record<string, unknown>): Promise<Product> {
  return apiRequest("/api/v1/catalog/products", { method: "POST", json: payload });
}

export function updateProduct(id: string, payload: Record<string, unknown>): Promise<Product> {
  return apiRequest(`/api/v1/catalog/products/${encodeURIComponent(id)}`, {
    method: "PATCH",
    json: payload,
  });
}

export function updatePrice(
  id: string,
  payload: { current_price: string; tax_rate: string; version: number },
): Promise<Product> {
  return apiRequest(`/api/v1/catalog/products/${encodeURIComponent(id)}/price`, {
    method: "PATCH",
    json: payload,
  });
}

export function setArchived(id: string, archived: boolean): Promise<Product> {
  const action = archived ? "archive" : "restore";
  return apiRequest(`/api/v1/catalog/products/${encodeURIComponent(id)}/${action}`, {
    method: "POST",
  });
}

export function priceHistory(id: string): Promise<PricePoint[]> {
  return apiRequest(`/api/v1/catalog/products/${encodeURIComponent(id)}/price-history`);
}
