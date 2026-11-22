/**
 * Ticket list filters (kept in the URL), labels, timeline wording, SLA wording and the
 * new-ticket form rules. Pure functions, unit-tested; the server decides everything again.
 */
import type {
  SlaState,
  TicketCategory,
  TicketEvent,
  TicketPriority,
  TicketStatus,
  TicketTriage,
  WarrantyStatus,
} from "./api";

export const TICKET_VIEWS = [
  "open",
  "unassigned",
  "breaching",
  "resolved",
  "closed",
  "all",
] as const;
export type TicketView = (typeof TICKET_VIEWS)[number];

export const TICKET_VIEW_LABELS: Record<TicketView, string> = {
  open: "Open",
  unassigned: "Not assigned",
  breaching: "Past SLA",
  resolved: "Resolved",
  closed: "Closed",
  all: "Everything",
};

/** Views that make sense for each audience (customers do not triage). */
export function viewsFor(role: string): readonly TicketView[] {
  if (role === "customer") return ["open", "resolved", "closed", "all"];
  if (role === "technician") return ["open", "breaching", "resolved", "all"];
  return TICKET_VIEWS;
}

export const PRIORITIES: readonly TicketPriority[] = ["p1", "p2", "p3", "p4"];

export const PRIORITY_LABELS: Record<TicketPriority, string> = {
  p1: "P1 · Urgent",
  p2: "P2 · High",
  p3: "P3 · Normal",
  p4: "P4 · Low",
};

export const CATEGORY_LABELS: Record<TicketCategory, string> = {
  not_working: "Not working",
  safety: "Safety risk (sparks, burning smell)",
  leak: "Leak",
  performance: "Not working well",
  noise: "Noise or vibration",
  damage: "Damaged",
  installation_issue: "Problem with the installation",
  maintenance_request: "Maintenance request",
  other: "Something else",
};

export const TICKET_STATUS_LABELS: Record<TicketStatus, string> = {
  open: "Open",
  assigned: "Assigned",
  in_progress: "In progress",
  on_hold: "On hold",
  resolved: "Resolved",
  closed: "Closed",
};

export const WARRANTY_LABELS: Record<WarrantyStatus, string> = {
  in_warranty: "In warranty",
  amc: "Covered by AMC",
  out_of_warranty: "Out of warranty",
  unknown: "No product linked",
};

export interface TicketQuery {
  view: TicketView;
  priority: TicketPriority | "";
  q: string;
  page: number;
  pageSize: number;
}

export const DEFAULT_TICKET_QUERY: TicketQuery = {
  view: "open",
  priority: "",
  q: "",
  page: 1,
  pageSize: 20,
};

function oneOf<T extends string>(list: readonly T[], value: string | null, fallback: T): T {
  return value !== null && (list as readonly string[]).includes(value) ? (value as T) : fallback;
}

export function parseTicketQuery(params: URLSearchParams): TicketQuery {
  const page = Number.parseInt(params.get("page") ?? "", 10);
  const priority = params.get("priority");
  return {
    view: oneOf(TICKET_VIEWS, params.get("view"), DEFAULT_TICKET_QUERY.view),
    priority:
      priority !== null && (PRIORITIES as readonly string[]).includes(priority)
        ? (priority as TicketPriority)
        : "",
    q: (params.get("q") ?? "").slice(0, 100),
    page: Number.isFinite(page) && page > 0 && page <= 10_000 ? page : 1,
    pageSize: DEFAULT_TICKET_QUERY.pageSize,
  };
}

export function serializeTicketQuery(query: TicketQuery): string {
  const params = new URLSearchParams();
  if (query.view !== DEFAULT_TICKET_QUERY.view) params.set("view", query.view);
  if (query.priority) params.set("priority", query.priority);
  if (query.q.trim()) params.set("q", query.q.trim());
  if (query.page > 1) params.set("page", String(query.page));
  return params.toString();
}

export function toTicketApiParams(query: TicketQuery): URLSearchParams {
  const params = new URLSearchParams();
  if (query.q.trim()) params.set("q", query.q.trim());
  if (query.priority) params.set("priority", query.priority);
  switch (query.view) {
    case "open":
      params.set("status", "open");
      params.set("sort", "sla_due_at");
      params.set("dir", "asc");
      break;
    case "unassigned":
      params.set("status", "unassigned");
      params.set("sort", "sla_due_at");
      params.set("dir", "asc");
      break;
    case "breaching":
      params.set("status", "open");
      params.set("breaching", "true");
      params.set("sort", "sla_due_at");
      params.set("dir", "asc");
      break;
    case "resolved":
    case "closed":
      params.set("status", query.view);
      params.set("sort", "created_at");
      params.set("dir", "desc");
      break;
    case "all":
      params.set("status", "all");
      params.set("sort", "created_at");
      params.set("dir", "desc");
      break;
  }
  params.set("page", String(query.page));
  params.set("page_size", String(query.pageSize));
  return params;
}

export function hasActiveTicketFilters(query: TicketQuery): boolean {
  return query.view !== DEFAULT_TICKET_QUERY.view || query.priority !== "" || query.q.trim() !== "";
}

// ------------------------------------------------------------------ SLA wording

const HOUR_MS = 3_600_000;

function span(ms: number): string {
  const hours = Math.round(Math.abs(ms) / HOUR_MS);
  if (hours < 1) return "under an hour";
  if (hours < 48) return `${hours} h`;
  return `${Math.round(hours / 24)} days`;
}

/** "Due in 5 h", "Overdue by 2 days", "Met", "Missed". */
export function slaText(dueAt: string, state: SlaState, now: Date): string {
  if (state === "met") return "SLA met";
  if (state === "missed") return "SLA missed";
  const left = new Date(dueAt).getTime() - now.getTime();
  return left >= 0 ? `Due in ${span(left)}` : `Overdue by ${span(left)}`;
}

/** Badge status for an SLA state (colours live in StatusBadge). */
export function slaBadge(state: SlaState): string {
  return `sla_${state}`;
}

// ------------------------------------------------------------------ timeline

/** One line describing a timeline entry (the body is shown separately). */
export function describeEvent(event: TicketEvent): string {
  const who = event.actor_name ?? "System";
  switch (event.event_type) {
    case "created":
      return `${who} raised the ticket`;
    case "assignment":
      return event.from_value
        ? `${who} reassigned it to ${event.to_value}`
        : `${who} assigned it to ${event.to_value}`;
    case "status_change": {
      const to = event.to_value as TicketStatus | null;
      if (to === "assigned" && event.from_value === "resolved") return `${who} reopened the ticket`;
      if (to === "closed" && event.from_value === "resolved") return `${who} closed the ticket`;
      return `${who} changed the status to ${to ? TICKET_STATUS_LABELS[to].toLowerCase() : "unknown"}`;
    }
    case "comment":
      return `${who} wrote`;
    case "internal_note":
      return `${who} added an internal note`;
    case "part_used":
      return `${who} used a part`;
    case "priority_change": {
      const to = event.to_value as TicketPriority | null;
      return `${who} changed the priority to ${to ? PRIORITY_LABELS[to] : "unknown"}`;
    }
    case "charge_change":
      return `${who} changed the charge (${event.from_value ?? "none"} → ${event.to_value ?? "none"})`;
    case "visit_booked":
      return `${who} booked visit ${event.to_value ?? ""}`.trim();
    case "category_change": {
      const to = event.to_value as TicketCategory | null;
      return `${who} changed the problem type to ${to ? CATEGORY_LABELS[to].toLowerCase() : "unknown"}`;
    }
    case "triage_applied":
      return `${who} applied the ${event.to_value === "llm" ? "AI" : "rule-based"} suggestion`;
  }
}

// ------------------------------------------------------------------ new ticket form

export interface TicketFormValues {
  customerId: string;
  assetId: string;
  category: TicketCategory | "";
  subject: string;
  description: string;
  priority: TicketPriority | "";
  channel: "phone" | "staff" | "email";
}

export type TicketFormErrors = Partial<Record<keyof TicketFormValues, string>>;

export function validateTicket(values: TicketFormValues, staff: boolean): TicketFormErrors {
  const errors: TicketFormErrors = {};
  if (staff && !values.customerId) errors.customerId = "Choose the customer.";
  if (!values.category) errors.category = "Choose what kind of problem it is.";
  const subject = values.subject.trim();
  if (subject.length < 5) errors.subject = "Give a short title (at least 5 characters).";
  else if (subject.length > 150) errors.subject = "Keep the title under 150 characters.";
  const description = values.description.trim();
  if (description.length < 10)
    errors.description = "Describe the problem (at least 10 characters).";
  else if (description.length > 4000)
    errors.description = "Keep the description under 4000 characters.";
  return errors;
}

/** Customers never send priority or channel (the server refuses them). */
export function toTicketInput(
  values: TicketFormValues,
  staff: boolean,
): {
  customer_id?: string;
  asset_id: string | null;
  category: TicketCategory;
  subject: string;
  description: string;
  priority?: TicketPriority;
  channel?: "phone" | "staff" | "email";
} {
  const base = {
    asset_id: values.assetId || null,
    category: values.category as TicketCategory,
    subject: values.subject.trim(),
    description: values.description.trim(),
  };
  if (!staff) return base;
  return {
    ...base,
    customer_id: values.customerId,
    channel: values.channel,
    ...(values.priority ? { priority: values.priority } : {}),
  };
}

// ------------------------------------------------------------------ triage card

/** Who made the suggestion, in words. */
export function triageSourceLabel(triage: Pick<TicketTriage, "source" | "model">): string {
  return triage.source === "llm"
    ? `AI suggestion${triage.model ? ` (${triage.model})` : ""}`
    : "Rule-based suggestion";
}

export function confidenceText(confidence: number): string {
  const percent = Math.round(Math.min(Math.max(confidence, 0), 1) * 100);
  const word = percent >= 80 ? "high" : percent >= 60 ? "medium" : "low";
  return `${percent}% (${word})`;
}
