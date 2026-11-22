/**
 * Lightweight, dependency-free charts. Each chart renders a visual for sighted
 * users and an equivalent data table for screen readers (charts are role="img"
 * with a summary label; the table carries the exact numbers).
 */
import { cn } from "@/lib/utils";

export interface Datum {
  label: string;
  value: number;
  /** Optional formatted value for display (defaults to the number). */
  display?: string;
  tone?: "primary" | "success" | "danger" | "muted";
}

const TONE_CLASS: Record<NonNullable<Datum["tone"]>, string> = {
  primary: "bg-primary",
  success: "bg-success",
  danger: "bg-danger",
  muted: "bg-slate-400",
};

const TONE_FILL: Record<NonNullable<Datum["tone"]>, string> = {
  primary: "fill-primary",
  success: "fill-success",
  danger: "fill-danger",
  muted: "fill-slate-400",
};

function SrTable({
  caption,
  data,
  valueHeader,
}: {
  caption: string;
  data: Datum[];
  valueHeader: string;
}) {
  return (
    <table className="sr-only">
      <caption>{caption}</caption>
      <thead>
        <tr>
          <th scope="col">Category</th>
          <th scope="col">{valueHeader}</th>
        </tr>
      </thead>
      <tbody>
        {data.map((d) => (
          <tr key={d.label}>
            <th scope="row">{d.label}</th>
            <td>{d.display ?? d.value}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Horizontal bars — best for comparing named categories such as pipeline stages. */
export function BarList({
  title,
  data,
  valueHeader = "Value",
  className,
}: {
  title: string;
  data: Datum[];
  valueHeader?: string;
  className?: string;
}) {
  const max = Math.max(1, ...data.map((d) => d.value));
  return (
    <figure className={cn("space-y-2.5", className)}>
      <div
        role="img"
        aria-label={`${title}: ${data.map((d) => `${d.label} ${d.display ?? d.value}`).join(", ")}`}
      >
        <ul aria-hidden className="space-y-2.5">
          {data.map((d) => (
            <li
              key={d.label}
              className="grid grid-cols-[7rem_1fr_3.5rem] items-center gap-3 text-sm"
            >
              <span className="truncate text-muted-foreground">{d.label}</span>
              <span className="h-2.5 overflow-hidden rounded-full bg-secondary">
                <span
                  className={cn("block h-full rounded-full", TONE_CLASS[d.tone ?? "primary"])}
                  style={{ width: `${(d.value / max) * 100}%` }}
                />
              </span>
              <span className="tabular text-right font-medium">{d.display ?? d.value}</span>
            </li>
          ))}
        </ul>
      </div>
      <SrTable caption={title} data={data} valueHeader={valueHeader} />
    </figure>
  );
}

/** Vertical columns with a baseline and gridlines — for counts over time. */
export function ColumnChart({
  title,
  data,
  valueHeader = "Value",
  height = 180,
}: {
  title: string;
  data: Datum[];
  valueHeader?: string;
  height?: number;
}) {
  const max = Math.max(1, ...data.map((d) => d.value));
  // Round the axis maximum up to a friendly number.
  const step = max <= 5 ? 1 : max <= 10 ? 2 : Math.ceil(max / 5);
  const axisMax = Math.ceil(max / step) * step;
  const ticks = Array.from({ length: axisMax / step + 1 }, (_, i) => i * step);
  const width = 100; // viewBox units; the SVG scales to the container width
  const plotTop = 8;
  const plotBottom = height - 24;
  const plotHeight = plotBottom - plotTop;
  const slot = width / data.length;
  const barWidth = slot * 0.56;
  const y = (v: number) => plotBottom - (v / axisMax) * plotHeight;

  return (
    <figure>
      <svg
        role="img"
        aria-label={`${title}: ${data.map((d) => `${d.label} ${d.display ?? d.value}`).join(", ")}`}
        viewBox={`0 0 ${width} ${height}`}
        preserveAspectRatio="none"
        className="h-[180px] w-full overflow-visible"
      >
        {ticks.map((t) => (
          <line
            key={t}
            x1={0}
            x2={width}
            y1={y(t)}
            y2={y(t)}
            className={t === 0 ? "stroke-slate-300" : "stroke-slate-200"}
            strokeWidth={0.3}
            vectorEffect="non-scaling-stroke"
          />
        ))}
        {data.map((d, i) => (
          <rect
            key={d.label}
            x={i * slot + (slot - barWidth) / 2}
            y={y(d.value)}
            width={barWidth}
            height={Math.max(0, plotBottom - y(d.value))}
            rx={0.8}
            className={TONE_FILL[d.tone ?? "primary"]}
          >
            <title>{`${d.label}: ${d.display ?? d.value}`}</title>
          </rect>
        ))}
      </svg>
      {/* HTML labels avoid distorted SVG text when the chart stretches. */}
      <div
        aria-hidden
        className="mt-1 grid text-center text-[11px] text-muted-foreground"
        style={{ gridTemplateColumns: `repeat(${data.length}, minmax(0, 1fr))` }}
      >
        {data.map((d) => (
          <span key={d.label} className="truncate">
            <span className="tabular block font-medium text-foreground">
              {d.display ?? d.value}
            </span>
            {d.label}
          </span>
        ))}
      </div>
      <SrTable caption={title} data={data} valueHeader={valueHeader} />
    </figure>
  );
}
