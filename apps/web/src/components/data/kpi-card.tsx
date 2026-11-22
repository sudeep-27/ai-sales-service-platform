import Link from "next/link";

import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

interface KpiCardProps {
  label: string;
  value: string | undefined;
  /** One line of context that makes the number actionable. */
  detail?: string;
  tone?: "default" | "attention";
  icon?: React.ComponentType<{ className?: string; "aria-hidden"?: boolean }>;
  href?: string;
  linkLabel?: string;
}

export function KpiCard({
  label,
  value,
  detail,
  tone = "default",
  icon: Icon,
  href,
  linkLabel,
}: KpiCardProps) {
  return (
    <div className="flex flex-col gap-2 rounded-lg border bg-card p-4">
      <div className="flex items-center justify-between gap-2">
        <p className="text-sm text-muted-foreground">{label}</p>
        {Icon ? <Icon aria-hidden className="size-4 text-muted-foreground" /> : null}
      </div>
      {value === undefined ? (
        <Skeleton className="h-7 w-24" />
      ) : (
        <p
          className={cn(
            "tabular text-2xl font-semibold tracking-tight",
            tone === "attention" && "text-warning",
          )}
        >
          {value}
        </p>
      )}
      <div className="flex min-h-5 items-center justify-between gap-2 text-xs text-muted-foreground">
        {detail ? <span>{detail}</span> : <span />}
        {href ? (
          <Link
            href={href}
            className="font-medium text-primary hover:underline focus-visible:outline-2 focus-visible:outline-ring"
          >
            {linkLabel ?? "View"}
          </Link>
        ) : null}
      </div>
    </div>
  );
}
