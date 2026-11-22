/**
 * Quotation list filters. They live in the URL (shareable, survive reloads) and use the
 * API's parameter names. Pure functions, unit-tested.
 */
export const QUOTATION_STATUS_FILTERS = [
  "active",
  "open",
  "draft",
  "pending_approval",
  "approved",
  "sent",
  "expired",
  "rejected",
  "converted",
  "superseded",
  "all",
] as const;
export type QuotationStatusFilter = (typeof QUOTATION_STATUS_FILTERS)[number];

export const STATUS_FILTER_LABELS: Record<QuotationStatusFilter, string> = {
  active: "All current",
  open: "Open (not yet decided)",
  draft: "Drafts",
  pending_approval: "Awaiting approval",
  approved: "Approved, not sent",
  sent: "Sent, awaiting customer",
  expired: "Expired",
  rejected: "Rejected",
  converted: "Accepted (became orders)",
  superseded: "Replaced by a revision",
  all: "Everything",
};

/** Filters that make sense for a customer looking at quotations sent to them. */
export const CUSTOMER_STATUS_FILTERS: readonly QuotationStatusFilter[] = [
  "active",
  "sent",
  "expired",
  "converted",
  "rejected",
];

export const QUOTATION_SORTS = [
  "-created_at",
  "created_at",
  "-grand_total",
  "grand_total",
  "valid_until",
] as const;
export type QuotationSort = (typeof QUOTATION_SORTS)[number];

export const SORT_LABELS: Record<QuotationSort, string> = {
  "-created_at": "Newest first",
  created_at: "Oldest first",
  "-grand_total": "Highest total",
  grand_total: "Lowest total",
  valid_until: "Expiring soonest",
};

export interface QuotationQuery {
  q: string;
  status: QuotationStatusFilter;
  sort: QuotationSort;
  customerId: string | null;
  leadId: string | null;
  page: number;
  pageSize: number;
}

export const DEFAULT_QUOTATION_QUERY: QuotationQuery = {
  q: "",
  status: "active",
  sort: "-created_at",
  customerId: null,
  leadId: null,
  page: 1,
  pageSize: 20,
};

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function oneOf<T extends string>(list: readonly T[], value: string | null, fallback: T): T {
  return value !== null && (list as readonly string[]).includes(value) ? (value as T) : fallback;
}

function uuidOrNull(value: string | null): string | null {
  return value && UUID.test(value) ? value : null;
}

export function parseQuotationQuery(params: URLSearchParams): QuotationQuery {
  const page = Number.parseInt(params.get("page") ?? "", 10);
  return {
    q: (params.get("q") ?? "").slice(0, 100),
    status: oneOf(QUOTATION_STATUS_FILTERS, params.get("status"), DEFAULT_QUOTATION_QUERY.status),
    sort: oneOf(QUOTATION_SORTS, params.get("sort"), DEFAULT_QUOTATION_QUERY.sort),
    customerId: uuidOrNull(params.get("customer_id")),
    leadId: uuidOrNull(params.get("lead_id")),
    page: Number.isFinite(page) && page > 0 && page <= 10_000 ? page : 1,
    pageSize: DEFAULT_QUOTATION_QUERY.pageSize,
  };
}

function setFilters(params: URLSearchParams, query: QuotationQuery): void {
  if (query.q.trim()) params.set("q", query.q.trim());
  if (query.customerId) params.set("customer_id", query.customerId);
  if (query.leadId) params.set("lead_id", query.leadId);
}

/** URL form: only non-default values, to keep links short. */
export function serializeQuotationQuery(query: QuotationQuery): string {
  const params = new URLSearchParams();
  setFilters(params, query);
  if (query.status !== DEFAULT_QUOTATION_QUERY.status) params.set("status", query.status);
  if (query.sort !== DEFAULT_QUOTATION_QUERY.sort) params.set("sort", query.sort);
  if (query.page > 1) params.set("page", String(query.page));
  return params.toString();
}

/** API form: always explicit about status, sorting and paging. */
export function toApiParams(query: QuotationQuery): URLSearchParams {
  const params = new URLSearchParams();
  setFilters(params, query);
  params.set("status", query.status);
  const descending = query.sort.startsWith("-");
  params.set("sort", descending ? query.sort.slice(1) : query.sort);
  params.set("dir", descending ? "desc" : "asc");
  params.set("page", String(query.page));
  params.set("page_size", String(query.pageSize));
  return params;
}

export function hasActiveQuotationFilters(query: QuotationQuery): boolean {
  return (
    query.q.trim() !== "" ||
    query.status !== DEFAULT_QUOTATION_QUERY.status ||
    query.customerId !== null ||
    query.leadId !== null
  );
}

/**
 * The status to show. A sent quotation past its validity date is still stored as `sent`
 * (reading never changes data); the server marks it with `is_expired`.
 */
export function displayStatus(status: string, isExpired: boolean): string {
  return isExpired ? "expired" : status;
}

/** "QT-2026-00012" or "QT-2026-00012 · rev 2". */
export function quotationLabel(number: string, revision: number): string {
  return revision > 1 ? `${number} · rev ${revision}` : number;
}
