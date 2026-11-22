/**
 * Installation visits and installed products. The server decides everything that matters:
 * whether a technician is free, what may happen next (`actions`), warranty dates and
 * maintenance dates. The UI only displays and submits.
 */
import { apiRequest } from "@/lib/api/client";
import type { OffsetPage } from "@/lib/api/types";

import { toAssetApiParams, toVisitApiParams, type AssetQuery, type JobsQuery } from "./query";

export type VisitStatus =
  "scheduled" | "en_route" | "in_progress" | "completed" | "needs_revisit" | "cancelled";
export type VisitType = "installation" | "maintenance" | "service" | "site_survey";
export type VisitAction = "reschedule" | "cancel" | "en_route" | "start" | "complete" | "revisit";
export type WarrantyState = "active" | "expired" | "none";

export interface VisitTechnician {
  id: string;
  full_name: string;
  /** Staff only. */
  phone: string | null;
}

export interface VisitListItem {
  id: string;
  appointment_number: string;
  type: VisitType;
  status: VisitStatus;
  scheduled_start: string;
  scheduled_end: string;
  customer_id: string;
  customer_name: string;
  site_address: string;
  order_id: string | null;
  order_number: string | null;
  ticket_id: string | null;
  ticket_number: string | null;
  maintenance_schedule_id: string | null;
  maintenance_task: string | null;
  technicians: VisitTechnician[];
}

export interface VisitItem {
  line_no: number;
  product_id: string;
  sku: string;
  description: string;
  quantity: string;
  units: number;
  /** Physical goods: issued from stock and registered to the customer on completion. */
  stocked: boolean;
}

export interface AssetSummary {
  id: string;
  product_name: string;
  quantity: number;
  serial_numbers: string[];
  warranty_ends_on: string | null;
}

export interface VisitDetail extends VisitListItem {
  /** Ticket subject or maintenance task for service and maintenance visits. */
  about: string | null;
  product_name: string | null;
  customer_phone: string | null;
  contact_phone: string | null;
  instructions: string | null;
  checklist: { label: string; done: boolean }[];
  completion_notes: string | null;
  revisit_reason: string | null;
  started_at: string | null;
  completed_at: string | null;
  cancel_reason: string | null;
  cancelled_at: string | null;
  cancelled_by_name: string | null;
  created_by_name: string | null;
  created_at: string;
  version: number;
  items: VisitItem[];
  assets: AssetSummary[];
  actions: VisitAction[];
}

export interface OrderInstallation {
  order_id: string;
  order_status: string;
  visits: VisitListItem[];
  can_schedule: boolean;
  schedule_blocked_reason: string | null;
  default_site_address: string | null;
  default_contact_phone: string | null;
}

export interface TechnicianOption {
  id: string;
  full_name: string;
  phone: string | null;
  /** Already booked in the requested window (null when no window was given). */
  busy: boolean | null;
}

export interface WindowInput {
  scheduled_start: string;
  scheduled_end: string;
  technician_ids: string[];
}

/** What the booking dialog collects; each kind of visit sends it to its own endpoint. */
export interface BookingInput extends WindowInput {
  site_address: string | null;
  contact_phone: string | null;
  instructions: string | null;
}

export interface InstallationInput extends BookingInput {
  order_id: string;
  site_address: string;
}

export interface MaintenanceItem {
  id: string;
  task: string;
  due_on: string;
  status: "upcoming" | "scheduled" | "done" | "skipped";
  overdue: boolean;
  asset_id: string;
  product_name: string;
  sku: string;
  customer_id: string;
  customer_name: string;
  site_address: string;
  appointment_id: string | null;
  appointment_number: string | null;
  scheduled_start: string | null;
}

export type MaintenanceStatusFilter = "due" | "open" | "scheduled" | "done" | "skipped" | "all";

export interface CompletionInput {
  version: number;
  checklist: { label: string; done: boolean }[];
  notes: string | null;
  serials: { line_no: number; serial_numbers: string[] }[];
}

export interface AssetListItem {
  id: string;
  product_id: string;
  product_name: string;
  sku: string;
  customer_id: string;
  customer_name: string;
  quantity: number;
  installed_on: string;
  site_address: string;
  status: "active" | "replaced" | "removed";
  warranty_ends_on: string | null;
  warranty_state: WarrantyState;
  next_maintenance_on: string | null;
  order_id: string | null;
  order_number: string | null;
}

export interface AssetDetail extends AssetListItem {
  serial_numbers: string[];
  warranties: {
    id: string;
    type: "manufacturer" | "installer" | "amc";
    starts_on: string;
    ends_on: string;
    terms: string | null;
    state: WarrantyState;
  }[];
  maintenance: {
    id: string;
    task: string;
    due_on: string;
    status: "upcoming" | "scheduled" | "done" | "skipped";
    closed_on: string | null;
    skip_reason: string | null;
    appointment_id: string | null;
  }[];
  appointment_id: string | null;
  appointment_number: string | null;
}

const VISITS = "/api/v1/appointments";
const visit = (id: string) => `${VISITS}/${encodeURIComponent(id)}`;

export const visitsApi = {
  list: (query: JobsQuery, today: string) =>
    apiRequest<OffsetPage<VisitListItem>>(`${VISITS}?${toVisitApiParams(query, today).toString()}`),
  get: (id: string) => apiRequest<VisitDetail>(visit(id)),
  forOrder: (orderId: string) =>
    apiRequest<OrderInstallation>(`/api/v1/orders/${encodeURIComponent(orderId)}/installation`),
  technicians: (window?: { start: string; end: string; excludeVisit?: string }) => {
    const params = new URLSearchParams();
    if (window) {
      params.set("start", window.start);
      params.set("end", window.end);
      if (window.excludeVisit) params.set("exclude_visit", window.excludeVisit);
    }
    const qs = params.toString();
    return apiRequest<TechnicianOption[]>(`/api/v1/technicians${qs ? `?${qs}` : ""}`);
  },
  schedule: (input: InstallationInput) =>
    apiRequest<VisitDetail>(VISITS, { method: "POST", json: input }),
  reschedule: (id: string, input: WindowInput & { version: number }) =>
    apiRequest<VisitDetail>(`${visit(id)}/reschedule`, { method: "POST", json: input }),
  cancel: (id: string, reason: string) =>
    apiRequest<VisitDetail>(`${visit(id)}/cancel`, { method: "POST", json: { reason } }),
  enRoute: (id: string) => apiRequest<VisitDetail>(`${visit(id)}/en-route`, { method: "POST" }),
  start: (id: string) => apiRequest<VisitDetail>(`${visit(id)}/start`, { method: "POST" }),
  complete: (id: string, input: CompletionInput) =>
    apiRequest<VisitDetail>(`${visit(id)}/complete`, { method: "POST", json: input }),
  revisit: (id: string, reason: string) =>
    apiRequest<VisitDetail>(`${visit(id)}/revisit`, { method: "POST", json: { reason } }),
};

export const maintenanceApi = {
  list: (status: MaintenanceStatusFilter, withinDays: number, q: string, page: number) => {
    const params = new URLSearchParams({
      status,
      within_days: String(withinDays),
      page: String(page),
      page_size: "20",
    });
    if (q.trim()) params.set("q", q.trim());
    return apiRequest<OffsetPage<MaintenanceItem>>(`/api/v1/maintenance?${params.toString()}`);
  },
  book: (id: string, input: BookingInput) =>
    apiRequest<VisitDetail>(`/api/v1/maintenance/${encodeURIComponent(id)}/visits`, {
      method: "POST",
      json: input,
    }),
  skip: (id: string, reason: string) =>
    apiRequest<unknown>(`/api/v1/maintenance/${encodeURIComponent(id)}/skip`, {
      method: "POST",
      json: { reason },
    }),
};

export const assetsApi = {
  list: (query: AssetQuery) =>
    apiRequest<OffsetPage<AssetListItem>>(`/api/v1/assets?${toAssetApiParams(query).toString()}`),
  get: (id: string) => apiRequest<AssetDetail>(`/api/v1/assets/${encodeURIComponent(id)}`),
  /** A customer's installed products (staff), for raising a ticket about one. */
  forCustomer: (customerId: string) =>
    apiRequest<OffsetPage<AssetListItem>>(
      `/api/v1/assets?${new URLSearchParams({ customer_id: customerId, page_size: "100" }).toString()}`,
    ),
};
