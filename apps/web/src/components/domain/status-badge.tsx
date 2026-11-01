import type { VariantProps } from "class-variance-authority";

import { Badge, type badgeVariants } from "@/components/ui/badge";
import { LEAD_STATUS_LABELS } from "@/features/leads/types";

type Tone = NonNullable<VariantProps<typeof badgeVariants>["variant"]>;

/**
 * Single source of truth for status → colour (docs/DESIGN_SYSTEM.md §1):
 * slate = not started, blue = in progress, amber = waiting/attention,
 * green = positive outcome, red = negative/blocked. Badges always include text.
 */
const STATUS_TONES: Record<string, Tone> = {
  // system health
  ok: "success",
  ready: "success",
  error: "danger",
  not_ready: "danger",
  // leads
  new: "neutral",
  contacted: "info",
  qualified: "info",
  site_survey: "info",
  quoted: "warning",
  won: "success",
  lost: "danger",
  overdue: "danger",
  unknown: "neutral",
  // quotations
  draft: "neutral",
  pending_approval: "warning",
  approved: "info",
  sent: "info",
  accepted: "success",
  rejected: "danger",
  expired: "neutral",
  superseded: "neutral",
  converted: "success",
  // orders
  confirmed: "info",
  awaiting_stock: "warning",
  scheduled: "info",
  installing: "info",
  installed: "success",
  closed: "success",
  cancelled: "danger",
  // payments (derived from recorded payments, never a button)
  unpaid: "warning",
  partially_paid: "info",
  paid: "success",
  recorded: "success",
  voided: "neutral",
  // visits (scheduled / cancelled shared with orders)
  en_route: "info",
  in_progress: "info",
  completed: "success",
  needs_revisit: "warning",
  // installed products
  under_warranty: "success",
  warranty_expired: "neutral",
  no_warranty: "neutral",
  upcoming: "info",
  done: "success",
  skipped: "neutral",
  // service tickets (in_progress / closed shared above)
  open: "warning",
  assigned: "info",
  on_hold: "warning",
  resolved: "success",
  p1: "danger",
  p2: "warning",
  p3: "info",
  p4: "neutral",
  sla_on_track: "neutral",
  sla_due_soon: "warning",
  sla_breached: "danger",
  sla_met: "success",
  sla_missed: "danger",
  in_warranty: "success",
  amc: "info",
  out_of_warranty: "warning",
  warranty_unknown: "neutral",
};

const STATUS_LABELS: Record<string, string> = {
  ok: "Operational",
  ready: "Ready",
  error: "Error",
  not_ready: "Not ready",
  overdue: "Overdue",
  unknown: "Unknown",
  pending_approval: "Awaiting approval",
  awaiting_stock: "Awaiting stock",
  unpaid: "Unpaid",
  partially_paid: "Part paid",
  paid: "Paid",
  recorded: "Received",
  voided: "Voided",
  en_route: "On the way",
  in_progress: "In progress",
  needs_revisit: "Needs another visit",
  under_warranty: "Under warranty",
  warranty_expired: "Warranty expired",
  no_warranty: "No warranty",
  on_hold: "On hold",
  p1: "P1 · Urgent",
  p2: "P2 · High",
  p3: "P3 · Normal",
  p4: "P4 · Low",
  sla_on_track: "On track",
  sla_due_soon: "Due soon",
  sla_breached: "Past SLA",
  sla_met: "SLA met",
  sla_missed: "SLA missed",
  in_warranty: "In warranty",
  amc: "Covered by AMC",
  out_of_warranty: "Out of warranty",
  warranty_unknown: "No product linked",
  ...LEAD_STATUS_LABELS,
};

export function StatusBadge({ status }: { status: string }) {
  const tone = STATUS_TONES[status] ?? "neutral";
  const label = STATUS_LABELS[status] ?? status.replaceAll("_", " ");
  return <Badge variant={tone}>{label}</Badge>;
}
