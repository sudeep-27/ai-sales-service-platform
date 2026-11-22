/**
 * Pure helpers for the reports page: period presets, display text and chart/CSV shapes.
 * No arithmetic on money beyond turning an amount into a bar length.
 */
import type { Datum } from "@/components/charts/charts";
import { formatMoney } from "@/lib/format";

import type { LeadsReport, PeriodQuery, QuotationsReport, ReportOverview } from "./api";

export type PresetKey = "3m" | "6m" | "12m" | "24m" | "custom";

export const PRESETS: { key: Exclude<PresetKey, "custom">; label: string; months: number }[] = [
  { key: "3m", label: "Last 3 months", months: 3 },
  { key: "6m", label: "Last 6 months", months: 6 },
  { key: "12m", label: "Last 12 months", months: 12 },
  { key: "24m", label: "Last 24 months", months: 24 },
];

export const DEFAULT_PRESET: PresetKey = "6m";

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

export function isIsoDate(value: string | null | undefined): value is string {
  if (!value || !ISO_DATE.test(value)) return false;
  const [y = 0, m = 0, d = 0] = value.split("-").map(Number);
  const date = new Date(Date.UTC(y, m - 1, d));
  return date.getUTCFullYear() === y && date.getUTCMonth() === m - 1 && date.getUTCDate() === d;
}

/** Same limit as the server (reporting/periods.py MAX_MONTHS). */
export const MAX_REPORT_MONTHS = 24;

/** Why a custom period cannot be applied, or null when it can (the server checks again). */
export function periodError(from: string, to: string): string | null {
  if (!isIsoDate(from) || !isIsoDate(to)) return "Choose both a start and an end date.";
  if (from > to) return "The start date must be on or before the end date.";
  const [fy = 0, fm = 0] = from.split("-").map(Number);
  const [ty = 0, tm = 0] = to.split("-").map(Number);
  if (ty * 12 + tm - (fy * 12 + fm) + 1 > MAX_REPORT_MONTHS) {
    return `Reports cover at most ${MAX_REPORT_MONTHS} calendar months; choose a shorter period.`;
  }
  return null;
}

/** First day of the month `months - 1` months before `today`'s month, to `today`. */
export function presetPeriod(months: number, today: string): Required<PeriodQuery> {
  const [y = 0, m = 1] = today.split("-").map(Number);
  const index = y * 12 + (m - 1) - (months - 1);
  const year = Math.floor(index / 12);
  const month = (index % 12) + 1;
  return { from: `${year}-${String(month).padStart(2, "0")}-01`, to: today };
}

export interface PeriodChoice {
  preset: PresetKey;
  query: PeriodQuery;
}

/** The period in the URL: `?period=12m`, or `?from=&to=` for a custom range. */
export function readPeriod(params: URLSearchParams, today: string): PeriodChoice {
  const from = params.get("from");
  const to = params.get("to");
  if (isIsoDate(from) || isIsoDate(to)) {
    return {
      preset: "custom",
      query: { from: isIsoDate(from) ? from : undefined, to: isIsoDate(to) ? to : undefined },
    };
  }
  const preset = PRESETS.find((p) => p.key === params.get("period"));
  const months = preset?.months ?? 6;
  return { preset: preset?.key ?? DEFAULT_PRESET, query: presetPeriod(months, today) };
}

export function rateText(rate: number | null): string {
  return rate === null ? "—" : `${Math.round(rate * 100)}%`;
}

export function hoursText(hours: number | null): string {
  if (hours === null) return "—";
  return hours >= 48 ? `${Math.round((hours / 24) * 10) / 10} days` : `${hours} h`;
}

/** "Oct 2026" → "Oct 26" (fits under a column). */
export function shortMonth(label: string): string {
  return label.replace(/ \d{2}(\d{2})$/, " $1");
}

export function moneyData(rows: { label: string; amount: string }[]): Datum[] {
  return rows.map((r) => ({
    label: r.label,
    value: Number(r.amount), // bar length only
    display: formatMoney(r.amount, { compact: true }),
  }));
}

export function funnelData(leads: LeadsReport): Datum[] {
  return [
    { label: "Created", value: leads.created },
    { label: "Quoted", value: leads.quoted },
    { label: "Won", value: leads.won },
  ];
}

function csvCell(value: string | number): string {
  const text = String(value);
  return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

/** The monthly figures as CSV (amounts exactly as the server sent them). */
export function monthlyCsv(report: ReportOverview): string {
  const tickets = new Map(report.service.monthly.map((m) => [m.month, m]));
  const header = [
    "Month",
    "Orders",
    "Booked (INR)",
    "Collected (INR)",
    "Tickets raised",
    "Tickets resolved",
  ];
  const rows = report.sales.monthly.map((m) => [
    m.month,
    m.orders,
    m.booked,
    m.collected,
    tickets.get(m.month)?.raised ?? 0,
    tickets.get(m.month)?.resolved ?? 0,
  ]);
  return [header, ...rows].map((row) => row.map(csvCell).join(",")).join("\n") + "\n";
}

/** Quotation outcomes for a bar list (sent = accepted + rejected + expired + awaiting). */
export function quotationOutcomeData(q: QuotationsReport): Datum[] {
  return [
    { label: "Accepted", value: q.accepted, tone: "success" },
    { label: "Awaiting decision", value: q.awaiting_decision, tone: "primary" },
    { label: "Rejected", value: q.rejected, tone: "danger" },
    { label: "Expired", value: q.expired, tone: "muted" },
  ];
}

/** Ratings from 5 stars down to 1 for a bar list. */
export function starData(distribution: number[]): Datum[] {
  return [5, 4, 3, 2, 1].map((star) => ({
    label: `${star} ${star === 1 ? "star" : "stars"}`,
    value: distribution[star - 1] ?? 0,
    tone: star <= 2 ? "danger" : star === 3 ? "muted" : "success",
  }));
}

export function ratingText(rating: number | null): string {
  return rating === null ? "—" : `${rating.toFixed(1)} / 5`;
}

export function daysText(days: number | null): string {
  if (days === null) return "—";
  return days < 1 ? "under a day" : `${days.toFixed(1)} days`;
}
