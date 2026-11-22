import { cn } from "@/lib/utils";

export interface TimelineItem {
  id: string;
  title: string;
  description?: string | null;
  meta: string;
  icon: React.ComponentType<{ className?: string; "aria-hidden"?: boolean }>;
  tone?: "default" | "primary" | "success" | "danger";
}

const TONE: Record<NonNullable<TimelineItem["tone"]>, string> = {
  default: "bg-secondary text-muted-foreground",
  primary: "bg-info-subtle text-info",
  success: "bg-success-subtle text-success",
  danger: "bg-danger-subtle text-danger",
};

/** Vertical activity timeline (newest first). Reused for leads and service tickets. */
export function Timeline({ items, label }: { items: TimelineItem[]; label: string }) {
  return (
    <ol aria-label={label} className="relative space-y-5">
      {items.map((item, index) => (
        <li key={item.id} className="relative flex gap-3">
          {index < items.length - 1 ? (
            <span
              aria-hidden
              className="absolute top-8 bottom-[-1.25rem] left-[0.9375rem] w-px bg-border"
            />
          ) : null}
          <span
            className={cn(
              "relative flex size-8 shrink-0 items-center justify-center rounded-full",
              TONE[item.tone ?? "default"],
            )}
          >
            <item.icon aria-hidden className="size-4" />
          </span>
          <div className="min-w-0 flex-1 pt-1">
            <p className="text-sm font-medium">{item.title}</p>
            {item.description ? (
              <p className="mt-0.5 text-sm text-muted-foreground">{item.description}</p>
            ) : null}
            <p className="mt-1 text-xs text-muted-foreground">{item.meta}</p>
          </div>
        </li>
      ))}
    </ol>
  );
}
