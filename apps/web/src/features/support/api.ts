/**
 * Service ticket API calls. Warranty status, chargeability, priority (for customers) and the
 * SLA deadline are decided by the server; `actions` says what the caller may do now.
 */
import type { BookingInput, VisitListItem } from "@/features/fieldservice/api";
import { apiRequest } from "@/lib/api/client";
import type { OffsetPage } from "@/lib/api/types";

import { toTicketApiParams, type TicketQuery } from "./query";

export type TicketStatus = "open" | "assigned" | "in_progress" | "on_hold" | "resolved" | "closed";
export type TicketPriority = "p1" | "p2" | "p3" | "p4";
export type TicketCategory =
  | "not_working"
  | "safety"
  | "leak"
  | "performance"
  | "noise"
  | "damage"
  | "installation_issue"
  | "maintenance_request"
  | "other";
export type WarrantyStatus = "in_warranty" | "amc" | "out_of_warranty" | "unknown";
export type SlaState = "on_track" | "due_soon" | "breached" | "met" | "missed";
export type TicketAction =
  | "assign"
  | "start"
  | "hold"
  | "resume"
  | "resolve"
  | "close"
  | "close_unresolved"
  | "confirm"
  | "reopen"
  | "comment"
  | "internal_note"
  | "record_part"
  | "book_visit"
  | "edit"
  | "apply_triage"
  | "rerun_triage";

export interface TicketListItem {
  id: string;
  ticket_number: string;
  subject: string;
  category: TicketCategory;
  priority: TicketPriority;
  status: TicketStatus;
  channel: "portal" | "phone" | "staff" | "email";
  customer_id: string;
  customer_name: string;
  asset_id: string | null;
  product_name: string | null;
  assigned_to: string | null;
  assignee_name: string | null;
  warranty_status: WarrantyStatus;
  sla_due_at: string;
  sla_state: SlaState;
  created_at: string;
}

export interface TicketEvent {
  id: string;
  event_type:
    | "created"
    | "status_change"
    | "assignment"
    | "comment"
    | "internal_note"
    | "part_used"
    | "priority_change"
    | "charge_change"
    | "visit_booked"
    | "category_change"
    | "triage_applied";
  from_value: string | null;
  to_value: string | null;
  body: string | null;
  is_internal: boolean;
  actor_name: string | null;
  by_customer: boolean;
  created_at: string;
}

export interface TicketPart {
  id: string;
  product_id: string;
  sku: string;
  description: string;
  quantity: number;
  /** Null for technicians. */
  unit_price: string | null;
  chargeable: boolean;
  recorded_by_name: string | null;
  created_at: string;
}

/** A triage suggestion (staff only): from the keyword rules or from an AI model. */
export interface TicketTriage {
  id: string;
  source: "rules" | "llm";
  category: TicketCategory;
  urgency: "low" | "medium" | "high" | "critical";
  suggested_priority: TicketPriority;
  summary: string;
  /** Why this priority: the safety rule, the words found and the category's urgency. */
  priority_reason: string;
  confidence: number;
  symptoms: string[];
  safety_terms: string[];
  needs_review: boolean;
  model: string | null;
  prompt_version: string;
  fallback_reason: string | null;
  matches_ticket: boolean;
  created_at: string;
}

export interface GuidancePassage {
  source_id: string;
  title: string;
  heading: string;
  version: string;
  content: string;
  /** Technician-only checks (the server never sends them to customers or sales staff). */
  for_technicians: boolean;
}

export interface TicketGuidance {
  safety_first: boolean;
  notice: string | null;
  passages: GuidancePassage[];
  note: string;
}

export interface PastTicket {
  ticket_number: string;
  category: TicketCategory;
  status: string;
  created_at: string;
  resolution_notes: string | null;
}

/** Technician-facing summary built from records and approved documents (no AI). */
export interface TicketBrief {
  ticket_number: string;
  headline: string;
  problem: string;
  problem_source: "triage" | "extract";
  priority: TicketPriority;
  priority_reason: string;
  safety_terms: string[];
  safety_note: string | null;
  product: string | null;
  serial_numbers: string[];
  installed_on: string | null;
  warranty: string;
  previous_tickets: PastTicket[];
  visits: string[];
  parts_used: string[];
  checks: GuidancePassage[];
  text: string;
}

export interface TicketDetail extends TicketListItem {
  description: string;
  is_chargeable: boolean;
  charge_amount: string | null;
  parts_value: string | null;
  first_response_at: string | null;
  resolved_at: string | null;
  closed_at: string | null;
  resolution_notes: string | null;
  created_by_name: string | null;
  version: number;
  customer: { id: string; full_name: string; phone: string | null; email: string | null };
  asset: {
    id: string;
    product_name: string;
    sku: string;
    site_address: string;
    installed_on: string;
    serial_numbers: string[];
    warranty_ends_on: string | null;
  } | null;
  events: TicketEvent[];
  parts: TicketPart[];
  visits: VisitListItem[];
  /** Null for customers, and before the first suggestion exists. */
  triage: TicketTriage | null;
  actions: TicketAction[];
}

export interface TicketInput {
  customer_id?: string;
  asset_id: string | null;
  category: TicketCategory;
  subject: string;
  description: string;
  priority?: TicketPriority;
  channel?: "phone" | "staff" | "email";
}

export interface TicketChange {
  version: number;
  priority?: TicketPriority;
  category?: TicketCategory;
  is_chargeable?: boolean;
  charge_amount?: string | null;
}

const BASE = "/api/v1/tickets";
const one = (id: string) => `${BASE}/${encodeURIComponent(id)}`;
const post = (id: string, action: string, json?: unknown) =>
  apiRequest<TicketDetail>(`${one(id)}/${action}`, { method: "POST", json });

export const ticketsApi = {
  list: (query: TicketQuery) =>
    apiRequest<OffsetPage<TicketListItem>>(`${BASE}?${toTicketApiParams(query).toString()}`),
  forAsset: (assetId: string) =>
    apiRequest<OffsetPage<TicketListItem>>(
      `${BASE}?${new URLSearchParams({ asset_id: assetId, status: "all", sort: "created_at", dir: "desc" }).toString()}`,
    ),
  get: (id: string) => apiRequest<TicketDetail>(one(id)),
  create: (input: TicketInput) => apiRequest<TicketDetail>(BASE, { method: "POST", json: input }),
  update: (id: string, change: TicketChange) =>
    apiRequest<TicketDetail>(one(id), { method: "PATCH", json: change }),
  assign: (id: string, technicianId: string) => post(id, "assign", { technician_id: technicianId }),
  start: (id: string) => post(id, "start"),
  hold: (id: string, reason: string) => post(id, "hold", { reason }),
  resume: (id: string) => post(id, "resume"),
  resolve: (id: string, notes: string) => post(id, "resolve", { notes }),
  close: (id: string, notes: string | null) => post(id, "close", { notes }),
  confirm: (id: string) => post(id, "confirm"),
  reopen: (id: string, reason: string) => post(id, "reopen", { reason }),
  comment: (id: string, body: string, internal: boolean) =>
    post(id, "comments", { body, internal }),
  recordPart: (id: string, productId: string, quantity: number) =>
    post(id, "parts", { product_id: productId, quantity }),
  bookVisit: (id: string, input: BookingInput) => post(id, "visits", input),
  rerunTriage: (id: string) => post(id, "triage/rerun"),
  applyTriage: (id: string, version: number) => post(id, "triage/apply", { version }),
  guidance: (id: string) => apiRequest<TicketGuidance>(`${one(id)}/guidance`),
  brief: (id: string) => apiRequest<TicketBrief>(`${one(id)}/brief`),
};
