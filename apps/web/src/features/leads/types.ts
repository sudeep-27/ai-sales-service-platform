/**
 * Lead domain types used by the UI. `api.ts` maps the CRM API (/api/v1/leads) onto them.
 * Money is a decimal string, timestamps are ISO-8601.
 */

export const LEAD_STATUSES = [
  "new",
  "contacted",
  "qualified",
  "site_survey",
  "quoted",
  "won",
  "lost",
] as const;
export type LeadStatus = (typeof LEAD_STATUSES)[number];

export const OPEN_STATUSES: readonly LeadStatus[] = [
  "new",
  "contacted",
  "qualified",
  "site_survey",
  "quoted",
];

export const LEAD_STATUS_LABELS: Record<LeadStatus, string> = {
  new: "New",
  contacted: "Contacted",
  qualified: "Qualified",
  site_survey: "Site survey",
  quoted: "Quoted",
  won: "Won",
  lost: "Lost",
};

export const LEAD_SOURCES = [
  "website",
  "recommendation",
  "assistant",
  "phone",
  "walk_in",
  "referral",
  "other",
] as const;
export type LeadSource = (typeof LEAD_SOURCES)[number];

export const LEAD_SOURCE_LABELS: Record<LeadSource, string> = {
  website: "Website",
  recommendation: "Recommendation",
  assistant: "Assistant",
  phone: "Phone",
  walk_in: "Walk-in",
  referral: "Referral",
  other: "Other",
};

export const ACTIVITY_TYPES = ["call", "visit", "whatsapp", "email", "note"] as const;
export type ManualActivityType = (typeof ACTIVITY_TYPES)[number];
export type ActivityType =
  ManualActivityType | "status_change" | "assignment" | "created" | "quotation" | "conversion";

export const ACTIVITY_LABELS: Record<ActivityType, string> = {
  call: "Call",
  visit: "Visit",
  whatsapp: "WhatsApp",
  email: "Email",
  note: "Note",
  status_change: "Status change",
  assignment: "Assignment",
  created: "Lead created",
  quotation: "Quotation",
  conversion: "Converted to order",
};

/** Activities that count as two-way contact with the customer. */
export const CONTACT_ACTIVITY_TYPES: readonly ActivityType[] = [
  "call",
  "visit",
  "whatsapp",
  "email",
];

export interface SalesRep {
  id: string;
  name: string;
}

export interface LeadActivity {
  id: string;
  type: ActivityType;
  summary: string;
  outcome: string | null;
  occurredAt: string;
  actorName: string;
}

export type LeadBand = "hot" | "warm" | "cold";

export interface ScoreReason {
  label: string;
  points: number;
}

/** Rule-based priority score computed by the server (app/ai/leadscore/rules.py). */
export interface LeadScore {
  score: number;
  band: LeadBand;
  /** Present on the lead detail only. */
  reasons: ScoreReason[];
  rulesVersion: string | null;
}

export interface LinkedQuotation {
  id: string;
  number: string;
  status: string;
  grandTotal: string;
  createdAt: string;
}

export interface Lead {
  id: string;
  leadNumber: string;
  customerId: string;
  customerName: string;
  phone: string | null;
  email: string | null;
  city: string;
  /** Category slug, e.g. "solar". */
  category: string | null;
  categoryName: string | null;
  source: LeadSource;
  status: LeadStatus;
  lostReason: string | null;
  assignedTo: string | null;
  assignedToName: string | null;
  estimatedValue: string | null;
  nextFollowUpAt: string | null;
  requirementsComplete: boolean;
  notes: string | null;
  createdAt: string;
  lastActivityAt: string;
  lastContactAt: string | null;
  closedAt: string | null;
  convertedOrderId: string | null;
  convertedOrderNumber: string | null;
  score: LeadScore;
  version: number;
  /** Detail view only (empty in lists). */
  activities: LeadActivity[];
  quotations: LinkedQuotation[];
}

export const LEAD_SORT_KEYS = [
  "customerName",
  "status",
  "score",
  "estimatedValue",
  "nextFollowUpAt",
  "createdAt",
] as const;
export type LeadSortKey = (typeof LEAD_SORT_KEYS)[number];
export type SortDirection = "asc" | "desc";

export interface LeadQuery {
  q: string;
  status: LeadStatus | "open" | "all";
  /** A category slug, or "all". */
  category: string;
  /** "all", "me", "unassigned" or a user id. */
  owner: string;
  overdueOnly: boolean;
  sortKey: LeadSortKey;
  sortDir: SortDirection;
  page: number;
  pageSize: number;
}

export const DEFAULT_LEAD_QUERY: LeadQuery = {
  q: "",
  status: "open",
  category: "all",
  owner: "all",
  overdueOnly: false,
  sortKey: "score",
  sortDir: "desc",
  page: 1,
  pageSize: 10,
};

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  pageSize: number;
}

export interface NewLeadInput {
  customerName: string;
  phone: string;
  email: string | null;
  city: string;
  category: string;
  source: LeadSource;
  estimatedValue: string | null;
  nextFollowUpAt: string;
  assignedTo: string | null;
  requirementsComplete: boolean;
  notes: string | null;
}

export interface StatusChangeInput {
  status: LeadStatus;
  lostReason: string | null;
  nextFollowUpAt: string | null;
  note: string | null;
}

export interface ActivityInput {
  type: ManualActivityType;
  summary: string;
  outcome: string | null;
  nextFollowUpAt: string | null;
}

/**
 * Manual status moves allowed by the API (app/crm/lead_states.py). "Won" is never a manual
 * choice: it happens when one of the lead's quotations is accepted and becomes an order.
 */
export const LEAD_TRANSITIONS: Record<LeadStatus, readonly LeadStatus[]> = {
  new: ["contacted", "qualified", "lost"],
  contacted: ["qualified", "site_survey", "quoted", "lost"],
  qualified: ["contacted", "site_survey", "quoted", "lost"],
  site_survey: ["qualified", "quoted", "lost"],
  quoted: ["site_survey", "lost"],
  lost: ["contacted"],
  won: [],
};

export function isOpen(status: LeadStatus): boolean {
  return OPEN_STATUSES.includes(status);
}

export function isOverdue(lead: Lead, now: Date): boolean {
  return (
    isOpen(lead.status) &&
    lead.nextFollowUpAt !== null &&
    new Date(lead.nextFollowUpAt).getTime() < now.getTime()
  );
}
