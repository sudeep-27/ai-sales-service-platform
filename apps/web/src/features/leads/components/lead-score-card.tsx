import { Info } from "lucide-react";

import { cn } from "@/lib/utils";

import type { LeadScore } from "../types";
import { LeadScoreBadge } from "./lead-badges";

/** Explains exactly why a lead has its score. Reused pattern for AI explanations. */
export function LeadScoreCard({ score }: { score: LeadScore }) {
  return (
    <section aria-labelledby="score-heading" className="rounded-lg border bg-card p-5">
      <div className="flex items-center justify-between gap-3">
        <h2 id="score-heading" className="text-sm font-semibold">
          Why this score?
        </h2>
        <LeadScoreBadge score={score.score} band={score.band} />
      </div>
      {score.reasons.length === 0 ? (
        <p className="mt-3 text-sm text-muted-foreground">
          No scoring signals yet — log activity to build a picture.
        </p>
      ) : (
        <ul className="mt-3 space-y-2">
          {score.reasons.map((reason) => (
            <li key={reason.label} className="flex items-start justify-between gap-3 text-sm">
              <span>{reason.label}</span>
              <span
                className={cn(
                  "tabular shrink-0 font-medium",
                  reason.points > 0 ? "text-success" : "text-danger",
                )}
              >
                {reason.points > 0 ? `+${reason.points}` : reason.points}
              </span>
            </li>
          ))}
        </ul>
      )}
      <p className="mt-4 flex gap-2 border-t pt-3 text-xs text-muted-foreground">
        <Info aria-hidden className="mt-0.5 size-3.5 shrink-0" />
        <span>
          Rule-based points calculated by the server (hot ≥ 70, warm ≥ 40), not a trained model.
          {score.rulesVersion ? ` Rules: ${score.rulesVersion}.` : ""}
        </span>
      </p>
    </section>
  );
}
