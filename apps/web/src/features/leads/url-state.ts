/** Lead list filters live in the URL so views are shareable and survive reloads. */
import { DEFAULT_LEAD_QUERY, LEAD_SORT_KEYS, LEAD_STATUSES, type LeadQuery } from "./types";

const OWNER =
  /^(?:all|me|unassigned|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$/i;

function oneOf<T extends string>(list: readonly T[], value: string | null): T | undefined {
  return value !== null && (list as readonly string[]).includes(value) ? (value as T) : undefined;
}

export function parseLeadQuery(params: URLSearchParams): LeadQuery {
  const status = params.get("status");
  const page = Number.parseInt(params.get("page") ?? "", 10);
  return {
    q: (params.get("q") ?? "").slice(0, 100),
    status:
      status === "all" || status === "open"
        ? status
        : (oneOf(LEAD_STATUSES, status) ?? DEFAULT_LEAD_QUERY.status),
    category: /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(params.get("category") ?? "")
      ? (params.get("category") ?? "all")
      : "all",
    owner: OWNER.test(params.get("owner") ?? "") ? (params.get("owner") ?? "all") : "all",
    overdueOnly: params.get("overdue") === "1",
    sortKey: oneOf(LEAD_SORT_KEYS, params.get("sort")) ?? DEFAULT_LEAD_QUERY.sortKey,
    sortDir:
      params.get("dir") === "asc"
        ? "asc"
        : params.get("dir") === "desc"
          ? "desc"
          : DEFAULT_LEAD_QUERY.sortDir,
    page: Number.isFinite(page) && page > 0 ? page : 1,
    pageSize: DEFAULT_LEAD_QUERY.pageSize,
  };
}

/** Serialise only non-default values to keep URLs short. */
export function serializeLeadQuery(query: LeadQuery): string {
  const params = new URLSearchParams();
  if (query.q.trim()) params.set("q", query.q.trim());
  if (query.status !== DEFAULT_LEAD_QUERY.status) params.set("status", query.status);
  if (query.category !== "all") params.set("category", query.category);
  if (query.owner !== "all") params.set("owner", query.owner);
  if (query.overdueOnly) params.set("overdue", "1");
  if (query.sortKey !== DEFAULT_LEAD_QUERY.sortKey) params.set("sort", query.sortKey);
  if (query.sortDir !== DEFAULT_LEAD_QUERY.sortDir) params.set("dir", query.sortDir);
  if (query.page > 1) params.set("page", String(query.page));
  return params.toString();
}

export function hasActiveFilters(query: LeadQuery): boolean {
  return (
    query.q.trim() !== "" ||
    query.status !== DEFAULT_LEAD_QUERY.status ||
    query.category !== "all" ||
    query.owner !== "all" ||
    query.overdueOnly
  );
}
