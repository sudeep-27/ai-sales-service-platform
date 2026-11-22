import { Flame } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

import type { LeadBand } from "../types";

const BAND_TONE = { hot: "warning", warm: "info", cold: "neutral" } as const;
const BAND_LABEL: Record<LeadBand, string> = { hot: "Hot", warm: "Warm", cold: "Cold" };

export function LeadScoreBadge({
  score,
  band,
  className,
}: {
  score: number;
  band: LeadBand;
  className?: string;
}) {
  return (
    <Badge variant={BAND_TONE[band]} className={cn("tabular", className)}>
      {band === "hot" ? <Flame aria-hidden /> : null}
      {score}
      <span className="font-normal">· {BAND_LABEL[band]}</span>
    </Badge>
  );
}
