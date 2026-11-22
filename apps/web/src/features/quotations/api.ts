/**
 * Quotation API calls and response shapes. Money is a decimal string everywhere; the UI only
 * displays amounts — every price, tax and total comes from the server (CLAUDE.md rule 5).
 */
import { apiRequest } from "@/lib/api/client";
import type { OffsetPage } from "@/lib/api/types";

import { toApiParams, type QuotationQuery } from "./query";

export type QuotationStatus =
  | "draft"
  | "pending_approval"
  | "approved"
  | "sent"
  | "accepted"
  | "rejected"
  | "expired"
  | "superseded"
  | "converted";

export type QuotationAction =
  | "edit"
  | "submit_approval"
  | "approve"
  | "return_to_draft"
  | "send"
  | "revise"
  | "accept"
  | "reject";

export interface QuotationListItem {
  id: string;
  quotation_number: string;
  revision: number;
  status: QuotationStatus;
  is_expired: boolean;
  customer_id: string;
  customer_name: string;
  lead_id: string | null;
  lead_number: string | null;
  currency: string;
  grand_total: string;
  valid_until: string;
  created_at: string;
  sent_at: string | null;
  created_by_name: string | null;
}

export interface QuotationItem {
  line_no: number;
  product_id: string;
  sku_snapshot: string;
  description_snapshot: string;
  quantity: string;
  unit_price: string;
  discount_percent: string;
  discount_amount: string;
  tax_rate: string;
  tax_amount: string;
  line_total: string;
}

export interface RevisionSummary {
  id: string;
  revision: number;
  status: QuotationStatus;
  is_expired: boolean;
  grand_total: string;
  created_at: string;
  sent_at: string | null;
}

export interface QuotationDetail {
  id: string;
  quotation_number: string;
  revision: number;
  parent_quotation_id: string | null;
  customer_id: string;
  lead_id: string | null;
  recommendation_run_id: string | null;
  status: QuotationStatus;
  valid_until: string;
  currency: string;
  subtotal: string;
  discount_total: string;
  tax_total: string;
  grand_total: string;
  discount_requires_approval: boolean;
  approved_at: string | null;
  sent_at: string | null;
  decided_at: string | null;
  rejected_reason: string | null;
  notes: string | null;
  created_at: string;
  version: number;
  items: QuotationItem[];
  is_expired: boolean;
  customer: {
    id: string;
    full_name: string;
    company_name: string | null;
    phone: string | null;
    email: string | null;
    gstin: string | null;
  };
  lead_number: string | null;
  created_by_name: string | null;
  approved_by_name: string | null;
  order_id: string | null;
  order_number: string | null;
  discount_limit_percent: string;
  revisions: RevisionSummary[];
  actions: QuotationAction[];
}

export interface PreviewLine {
  line_no: number;
  product_id: string;
  sku: string;
  description: string;
  quantity: string;
  unit_price: string;
  discount_percent: string;
  discount_amount: string;
  tax_rate: string;
  tax_amount: string;
  line_total: string;
  exceeds_discount_limit: boolean;
}

export interface QuotationPreview {
  currency: string;
  items: PreviewLine[];
  subtotal: string;
  discount_total: string;
  tax_total: string;
  grand_total: string;
  discount_requires_approval: boolean;
  discount_limit_percent: string;
}

/** What the client may send for a line: never a price, tax rate or total. */
export interface LineInput {
  product_id: string;
  quantity: string;
  discount_percent: string;
}

export interface QuotationCreateInput {
  customer_id: string;
  lead_id: string | null;
  /** The recommendation this quotation is prepared from (to measure recommendations). */
  recommendation_run_id?: string | null;
  valid_until: string | null;
  notes: string | null;
  items: LineInput[];
}

export interface QuotationUpdateInput {
  version: number;
  valid_until: string | null;
  notes: string | null;
  items: LineInput[];
}

export interface CustomerOption {
  id: string;
  full_name: string;
  company_name: string | null;
  phone: string | null;
  email: string | null;
}

export interface LeadForQuotation {
  id: string;
  lead_number: string;
  customer_id: string;
  customer_name: string;
  phone: string | null;
  email: string | null;
  status: string;
}

export interface CreatedOrder {
  id: string;
  order_number: string;
  status: string;
  grand_total: string;
}

const BASE = "/api/v1/quotations";
const one = (id: string) => `${BASE}/${encodeURIComponent(id)}`;
const action = (id: string, name: string) => `${one(id)}/${name}`;

export const quotationsApi = {
  list: (query: QuotationQuery) =>
    apiRequest<OffsetPage<QuotationListItem>>(`${BASE}?${toApiParams(query).toString()}`),
  get: (id: string) => apiRequest<QuotationDetail>(one(id)),
  preview: (items: LineInput[], signal?: AbortSignal) =>
    apiRequest<QuotationPreview>(`${BASE}/preview`, { method: "POST", json: { items }, signal }),
  create: (input: QuotationCreateInput) =>
    apiRequest<QuotationDetail>(BASE, { method: "POST", json: input }),
  update: (id: string, input: QuotationUpdateInput) =>
    apiRequest<QuotationDetail>(one(id), { method: "PATCH", json: input }),
  submitForApproval: (id: string) =>
    apiRequest<QuotationDetail>(action(id, "submit-approval"), { method: "POST" }),
  approve: (id: string) => apiRequest<QuotationDetail>(action(id, "approve"), { method: "POST" }),
  returnToDraft: (id: string) =>
    apiRequest<QuotationDetail>(action(id, "return-to-draft"), { method: "POST" }),
  send: (id: string) => apiRequest<QuotationDetail>(action(id, "send"), { method: "POST" }),
  revise: (id: string) => apiRequest<QuotationDetail>(action(id, "revise"), { method: "POST" }),
  reject: (id: string, reason: string) =>
    apiRequest<QuotationDetail>(action(id, "reject"), { method: "POST", json: { reason } }),
  accept: (id: string) => apiRequest<CreatedOrder>(action(id, "accept"), { method: "POST" }),
  searchCustomers: (q: string) =>
    apiRequest<CustomerOption[]>(`/api/v1/customers?${new URLSearchParams({ q }).toString()}`),
  getCustomer: (id: string) =>
    apiRequest<CustomerOption>(`/api/v1/customers/${encodeURIComponent(id)}`),
  getLead: (id: string) => apiRequest<LeadForQuotation>(`/api/v1/leads/${encodeURIComponent(id)}`),
};
