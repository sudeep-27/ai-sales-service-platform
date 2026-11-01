/**
 * Recommendation API calls. The ranking, scores and explanations all come from the server's
 * rule-based engine (docs/AI_DESIGN.md §A); the UI only displays them.
 */
import { apiRequest } from "@/lib/api/client";
import type { OffsetPage } from "@/lib/api/types";

export type RecommendationCategory = "solar" | "cctv" | "purifier";
export type QuestionType = "number" | "integer" | "money" | "select" | "boolean" | "text";
export type RunAction = "request_quote" | "start_quotation" | "view_lead";

export interface Question {
  key: string;
  label: string;
  type: QuestionType;
  required: boolean;
  unit: string | null;
  help: string | null;
  options: { value: string; label: string }[];
  default: string | number | boolean | null;
  minimum: number | null;
  maximum: number | null;
}

export interface Questionnaire {
  category: RecommendationCategory;
  category_name: string;
  title: string;
  intro: string;
  questions: Question[];
  /** Groups of fields where at least one must be answered. */
  one_of: string[][];
}

export interface Derived {
  key: string;
  label: string;
  value: number;
  unit: string | null;
  text: string;
  note: string | null;
}

export interface Factor {
  key: string;
  label: string;
  weight: number;
  raw: string;
  normalised: number;
  contribution: number;
  sentence: string;
}

export interface RecommendedProduct {
  product_id: string;
  sku: string;
  name: string;
  rank: number;
  total_score: number;
  /** Price when the recommendation was made (decimal string). */
  price: string;
  headline: string;
  factors: Factor[];
  warnings: string[];
}

export interface ExcludedProduct {
  product_id: string;
  sku: string;
  name: string;
  price: string;
  reasons: string[];
}

export interface RunListItem {
  id: string;
  category: RecommendationCategory;
  category_name: string;
  created_at: string;
  created_by_name: string | null;
  customer_id: string | null;
  customer_name: string | null;
  lead_id: string | null;
  lead_number: string | null;
  eligible_count: number;
  top_product_name: string | null;
  top_score: number | null;
  quote_requested_at: string | null;
}

export interface RunDetail extends RunListItem {
  inputs: Record<string, unknown>;
  derived: Derived[];
  assumptions: string[];
  recommendations: RecommendedProduct[];
  excluded: ExcludedProduct[];
  nearest: ExcludedProduct[];
  engine_version: string;
  ruleset_version: string;
  actions: RunAction[];
}

export interface RunInput {
  inputs: Record<string, string | number | boolean>;
  lead_id?: string;
  customer_id?: string;
}

export interface RunListQuery {
  leadId?: string;
  customerId?: string;
  page?: number;
  pageSize?: number;
}

const BASE = "/api/v1/recommendations";
const runUrl = (id: string) => `${BASE}/runs/${encodeURIComponent(id)}`;

export function runListParams(query: RunListQuery): URLSearchParams {
  const params = new URLSearchParams();
  if (query.leadId) params.set("lead_id", query.leadId);
  if (query.customerId) params.set("customer_id", query.customerId);
  params.set("page", String(query.page ?? 1));
  params.set("page_size", String(query.pageSize ?? 20));
  return params;
}

export const recommendationsApi = {
  questionnaires: () => apiRequest<Questionnaire[]>(`${BASE}/questionnaires`),
  run: (category: RecommendationCategory, input: RunInput) =>
    apiRequest<RunDetail>(`${BASE}/${category}/runs`, { method: "POST", json: input }),
  get: (id: string) => apiRequest<RunDetail>(runUrl(id)),
  list: (query: RunListQuery = {}) =>
    apiRequest<OffsetPage<RunListItem>>(`${BASE}/runs?${runListParams(query).toString()}`),
  requestQuote: (id: string, notes: string | null) =>
    apiRequest<RunDetail>(`${runUrl(id)}/request-quote`, { method: "POST", json: notes ? { notes } : {} }),
};
