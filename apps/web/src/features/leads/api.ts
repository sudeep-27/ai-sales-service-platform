/**
 * CRM API calls and the mapping between API shapes (snake_case) and the UI's lead types.
 * The mapping functions are pure and unit-tested.
 */
import { apiRequest } from "@/lib/api/client";
import type { OffsetPage } from "@/lib/api/types";

import type {
  ActivityInput,
  Lead,
  LeadBand,
  LeadQuery,
  LeadSortKey,
  LeadSource,
  LeadStatus,
  NewLeadInput,
  ActivityType,
  SalesRep,
  StatusChangeInput,
} from "./types";

// ------------------------------------------------------------------ API shapes

export interface ApiLead {
  id: string;
  lead_number: string;
  customer_id: string;
  customer_name: string;
  phone: string | null;
  email: string | null;
  city: string | null;
  category_slug: string | null;
  category_name: string | null;
  source: LeadSource;
  status: LeadStatus;
  lost_reason: string | null;
  assigned_to: string | null;
  assigned_to_name: string | null;
  estimated_value: string | null;
  next_follow_up_at: string | null;
  requirements_complete: boolean;
  notes: string | null;
  created_at: string;
  last_activity_at: string;
  last_contact_at: string | null;
  closed_at: string | null;
  converted_order_id: string | null;
  score: number;
  band: LeadBand;
  version: number;
}

export interface ApiLeadDetail extends ApiLead {
  score_reasons: { label: string; points: number }[];
  score_rules_version: string;
  activities: {
    id: string;
    type: ActivityType;
    summary: string;
    outcome: string | null;
    occurred_at: string;
    actor_name: string | null;
  }[];
  quotations: {
    id: string;
    quotation_number: string;
    status: string;
    grand_total: string;
    created_at: string;
  }[];
  converted_order_number: string | null;
}

export interface LeadBrief {
  id: string;
  lead_number: string;
  customer_name: string;
  status: LeadStatus;
  city: string | null;
  estimated_value: string | null;
  next_follow_up_at: string | null;
  score: number;
  band: LeadBand;
}

export interface LeadSummary {
  scope: "mine" | "team";
  open_count: number;
  open_pipeline: string;
  hot_count: number;
  overdue_count: number;
  won_90d: number;
  lost_90d: number;
  win_rate_90d: string | null;
  by_status: { status: LeadStatus; count: number }[];
  new_per_week: { week_start: string; count: number }[];
  overdue: LeadBrief[];
  top: LeadBrief[];
  team:
    | {
        user_id: string | null;
        name: string;
        open: number;
        overdue: number;
        pipeline: string;
        won_90d: number;
        won_value_90d: string;
      }[]
    | null;
}

// ------------------------------------------------------------------ mapping

export function toLead(api: ApiLead | ApiLeadDetail): Lead {
  const detail = "activities" in api ? api : null;
  return {
    id: api.id,
    leadNumber: api.lead_number,
    customerId: api.customer_id,
    customerName: api.customer_name,
    phone: api.phone,
    email: api.email,
    city: api.city ?? "",
    category: api.category_slug,
    categoryName: api.category_name,
    source: api.source,
    status: api.status,
    lostReason: api.lost_reason,
    assignedTo: api.assigned_to,
    assignedToName: api.assigned_to_name,
    estimatedValue: api.estimated_value,
    nextFollowUpAt: api.next_follow_up_at,
    requirementsComplete: api.requirements_complete,
    notes: api.notes,
    createdAt: api.created_at,
    lastActivityAt: api.last_activity_at,
    lastContactAt: api.last_contact_at,
    closedAt: api.closed_at,
    convertedOrderId: api.converted_order_id,
    convertedOrderNumber: detail?.converted_order_number ?? null,
    score: {
      score: api.score,
      band: api.band,
      reasons: detail?.score_reasons ?? [],
      rulesVersion: detail?.score_rules_version ?? null,
    },
    version: api.version,
    activities:
      detail?.activities.map((a) => ({
        id: a.id,
        type: a.type,
        summary: a.summary,
        outcome: a.outcome,
        occurredAt: a.occurred_at,
        actorName: a.actor_name ?? "System",
      })) ?? [],
    quotations:
      detail?.quotations.map((q) => ({
        id: q.id,
        number: q.quotation_number,
        status: q.status,
        grandTotal: q.grand_total,
        createdAt: q.created_at,
      })) ?? [],
  };
}

const SORT_PARAM: Record<LeadSortKey, string> = {
  customerName: "customer_name",
  status: "status",
  score: "score",
  estimatedValue: "estimated_value",
  nextFollowUpAt: "next_follow_up_at",
  createdAt: "created_at",
};

export function toListParams(query: LeadQuery): URLSearchParams {
  const params = new URLSearchParams({
    status: query.status,
    sort: SORT_PARAM[query.sortKey],
    dir: query.sortDir,
    page: String(query.page),
    page_size: String(query.pageSize),
  });
  if (query.q.trim()) params.set("q", query.q.trim());
  if (query.category !== "all") params.set("category", query.category);
  if (query.owner !== "all") params.set("owner", query.owner);
  if (query.overdueOnly) params.set("overdue", "true");
  return params;
}

export function toCreateBody(input: NewLeadInput): Record<string, unknown> {
  return {
    customer_name: input.customerName,
    phone: input.phone,
    email: input.email,
    city: input.city,
    category_slug: input.category,
    source: input.source,
    estimated_value: input.estimatedValue,
    next_follow_up_at: input.nextFollowUpAt,
    assigned_to: input.assignedTo,
    requirements_complete: input.requirementsComplete,
    notes: input.notes,
  };
}

// ------------------------------------------------------------------ calls

const BASE = "/api/v1/leads";
const one = (id: string) => `${BASE}/${encodeURIComponent(id)}`;

export const leadsApi = {
  list: (query: LeadQuery) =>
    apiRequest<OffsetPage<ApiLead>>(`${BASE}?${toListParams(query).toString()}`),
  get: (id: string) => apiRequest<ApiLeadDetail>(one(id)),
  summary: () => apiRequest<LeadSummary>(`${BASE}/summary`),
  assignees: () =>
    apiRequest<{ id: string; name: string; role: string }[]>(`${BASE}/assignees`).then(
      (rows): SalesRep[] => rows.map((r) => ({ id: r.id, name: r.name })),
    ),
  create: (input: NewLeadInput) =>
    apiRequest<ApiLeadDetail>(BASE, { method: "POST", json: toCreateBody(input) }),
  changeStatus: (id: string, input: StatusChangeInput) =>
    apiRequest<ApiLeadDetail>(`${one(id)}/status`, {
      method: "POST",
      json: {
        status: input.status,
        lost_reason: input.lostReason,
        next_follow_up_at: input.nextFollowUpAt,
        note: input.note,
      },
    }),
  assign: (id: string, userId: string | null) =>
    apiRequest<ApiLeadDetail>(`${one(id)}/assign`, { method: "POST", json: { user_id: userId } }),
  logActivity: (id: string, input: ActivityInput) =>
    apiRequest<ApiLeadDetail>(`${one(id)}/activities`, {
      method: "POST",
      json: {
        type: input.type,
        summary: input.summary,
        outcome: input.outcome,
        next_follow_up_at: input.nextFollowUpAt,
      },
    }),
};
