/**
 * Product list filters. They live in the URL (shareable, survive reloads) and use the
 * same parameter names as the API, including `spec.<key>` / `spec.<key>.min|max`.
 */
export const PRODUCT_SORTS = ["name", "-name", "price", "-price", "newest", "oldest"] as const;
export type ProductSort = (typeof PRODUCT_SORTS)[number];

export const PRODUCT_STATUSES = ["published", "draft", "archived", "active", "all"] as const;
export type ProductStatus = (typeof PRODUCT_STATUSES)[number];

export type TriState = "any" | "yes" | "no";

export interface ProductQuery {
  q: string;
  categoryId: string | null;
  minPrice: string;
  maxPrice: string;
  inStock: TriState;
  installation: TriState;
  status: ProductStatus;
  sort: ProductSort;
  page: number;
  pageSize: number;
  /** `spec.<key>` or `spec.<key>.min|max` → value; only used with a category. */
  specs: Record<string, string>;
}

export const DEFAULT_PRODUCT_QUERY: ProductQuery = {
  q: "",
  categoryId: null,
  minPrice: "",
  maxPrice: "",
  inStock: "any",
  installation: "any",
  status: "published",
  sort: "name",
  page: 1,
  pageSize: 20,
  specs: {},
};

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const PRICE = /^\d{1,10}(?:\.\d{1,2})?$/;
const SPEC_PARAM = /^spec\.[a-z][a-z0-9_]{0,39}(?:\.(?:min|max))?$/;

function oneOf<T extends string>(list: readonly T[], value: string | null, fallback: T): T {
  return value !== null && (list as readonly string[]).includes(value) ? (value as T) : fallback;
}

function triState(value: string | null): TriState {
  return value === "true" ? "yes" : value === "false" ? "no" : "any";
}

export function isValidPrice(value: string): boolean {
  return value === "" || PRICE.test(value);
}

export function parseProductQuery(params: URLSearchParams): ProductQuery {
  const page = Number.parseInt(params.get("page") ?? "", 10);
  const category = params.get("category_id");
  const categoryId = category && UUID.test(category) ? category : null;
  const specs: Record<string, string> = {};
  if (categoryId) {
    params.forEach((value, key) => {
      if (SPEC_PARAM.test(key) && value.trim() !== "") specs[key] = value.slice(0, 100);
    });
  }
  const minPrice = params.get("min_price") ?? "";
  const maxPrice = params.get("max_price") ?? "";
  return {
    q: (params.get("q") ?? "").slice(0, 100),
    categoryId,
    minPrice: PRICE.test(minPrice) ? minPrice : "",
    maxPrice: PRICE.test(maxPrice) ? maxPrice : "",
    inStock: triState(params.get("in_stock")),
    installation: triState(params.get("installation_required")),
    status: oneOf(PRODUCT_STATUSES, params.get("status"), DEFAULT_PRODUCT_QUERY.status),
    sort: oneOf(PRODUCT_SORTS, params.get("sort"), DEFAULT_PRODUCT_QUERY.sort),
    page: Number.isFinite(page) && page > 0 && page <= 10_000 ? page : 1,
    pageSize: DEFAULT_PRODUCT_QUERY.pageSize,
    specs,
  };
}

function setCommon(params: URLSearchParams, query: ProductQuery): void {
  if (query.q.trim()) params.set("q", query.q.trim());
  if (query.categoryId) params.set("category_id", query.categoryId);
  if (query.minPrice) params.set("min_price", query.minPrice);
  if (query.maxPrice) params.set("max_price", query.maxPrice);
  if (query.inStock !== "any") params.set("in_stock", query.inStock === "yes" ? "true" : "false");
  if (query.installation !== "any") {
    params.set("installation_required", query.installation === "yes" ? "true" : "false");
  }
  if (query.categoryId) {
    for (const [key, value] of Object.entries(query.specs).sort()) {
      if (value.trim()) params.set(key, value.trim());
    }
  }
}

/** URL form: only non-default values, to keep links short. */
export function serializeProductQuery(query: ProductQuery): string {
  const params = new URLSearchParams();
  setCommon(params, query);
  if (query.status !== DEFAULT_PRODUCT_QUERY.status) params.set("status", query.status);
  if (query.sort !== DEFAULT_PRODUCT_QUERY.sort) params.set("sort", query.sort);
  if (query.page > 1) params.set("page", String(query.page));
  return params.toString();
}

/** API form: always explicit about paging and sorting. */
export function toApiParams(query: ProductQuery): URLSearchParams {
  const params = new URLSearchParams();
  setCommon(params, query);
  params.set("status", query.status);
  params.set("sort", query.sort);
  params.set("page", String(query.page));
  params.set("page_size", String(query.pageSize));
  return params;
}

export function hasActiveProductFilters(query: ProductQuery): boolean {
  return (
    query.q.trim() !== "" ||
    query.categoryId !== null ||
    query.minPrice !== "" ||
    query.maxPrice !== "" ||
    query.inStock !== "any" ||
    query.installation !== "any" ||
    query.status !== DEFAULT_PRODUCT_QUERY.status
  );
}
