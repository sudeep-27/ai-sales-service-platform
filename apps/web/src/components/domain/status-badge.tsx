import type { VariantProps } from "class-variance-authority";

import { Badge, type badgeVariants } from "@/components/ui/badge";

type Tone = NonNullable<VariantProps<typeof badgeVariants>["variant"]>;

/**
 * Single source of truth for status → colour (docs/DESIGN_SYSTEM.md §1).
 * Statuses from every module are registered here as they are introduced.
 */
const STATUS_TONES: Record<string, Tone> = {
  ok: "success",
  ready: "success",
  error: "danger",
  not_ready: "danger",
  unknown: "neutral",
};

const STATUS_LABELS: Record<string, string> = {
  ok: "Operational",
  ready: "Ready",
  error: "Error",
  not_ready: "Not ready",
  unknown: "Unknown",
};

export function StatusBadge({ status }: { status: string }) {
  const tone = STATUS_TONES[status] ?? "neutral";
  const label = STATUS_LABELS[status] ?? status.replaceAll("_", " ");
  return <Badge variant={tone}>{label}</Badge>;
}
