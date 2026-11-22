/** Display formatting. Values are formatted for India (en-IN, Asia/Kolkata). */

const TIME_ZONE = "Asia/Kolkata";

const inrFormatter = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
});

/** Rupees and paise, for documents such as quotations where every paisa must show. */
const inrExactFormatter = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const inrCompactFormatter = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  notation: "compact",
  maximumFractionDigits: 1,
});

const dateFormatter = new Intl.DateTimeFormat("en-IN", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: TIME_ZONE,
});

const dateTimeFormatter = new Intl.DateTimeFormat("en-IN", {
  day: "numeric",
  month: "short",
  hour: "numeric",
  minute: "2-digit",
  timeZone: TIME_ZONE,
});

const dayFormatter = new Intl.DateTimeFormat("en-IN", {
  weekday: "short",
  day: "numeric",
  month: "short",
  timeZone: TIME_ZONE,
});

const timeFormatter = new Intl.DateTimeFormat("en-IN", {
  hour: "numeric",
  minute: "2-digit",
  timeZone: TIME_ZONE,
});

const numberFormatter = new Intl.NumberFormat("en-IN");

/**
 * Format a money amount given as a decimal string (the API contract).
 * Display only: never use the result, or Number(amount), for arithmetic.
 */
export function formatMoney(
  amount: string | null,
  options: { compact?: boolean; exact?: boolean } = {},
): string {
  if (amount === null || amount === "") {
    return "—";
  }
  const value = Number(amount);
  if (!Number.isFinite(value)) {
    return "—";
  }
  const formatter = options.compact
    ? inrCompactFormatter
    : options.exact
      ? inrExactFormatter
      : inrFormatter;
  return formatter.format(value);
}

export function formatNumber(value: number): string {
  return numberFormatter.format(value);
}

export function formatPercent(value: number): string {
  return `${Math.round(value * 100)}%`;
}

export function formatDate(iso: string | null): string {
  return iso ? dateFormatter.format(new Date(iso)) : "—";
}

export function formatDateTime(iso: string | null): string {
  return iso ? dateTimeFormatter.format(new Date(iso)) : "—";
}

const DAY_MS = 86_400_000;

/** Whole days from `now` until `iso` (negative = in the past). */
export function daysFromNow(iso: string, now: Date = new Date()): number {
  return Math.round((new Date(iso).getTime() - now.getTime()) / DAY_MS);
}

/** "today", "in 3 days", "5 days ago". */
export function formatRelativeDays(iso: string | null, now: Date = new Date()): string {
  if (!iso) {
    return "—";
  }
  const days = daysFromNow(iso, now);
  if (days === 0) return "today";
  if (days === 1) return "tomorrow";
  if (days === -1) return "yesterday";
  return days > 0 ? `in ${days} days` : `${Math.abs(days)} days ago`;
}

/** Convert an ISO timestamp to the value of an <input type="date"> in IST. */
export function toDateInputValue(iso: string | null): string {
  if (!iso) return "";
  return new Intl.DateTimeFormat("en-CA", { timeZone: TIME_ZONE }).format(new Date(iso));
}

/** Convert an <input type="date"> value (IST calendar day) to an ISO timestamp at 10:00 IST. */
export function fromDateInputValue(value: string): string {
  return new Date(`${value}T10:00:00+05:30`).toISOString();
}

/** Today's date in IST as YYYY-MM-DD (for min= on date inputs). */
export function todayInputValue(now: Date = new Date()): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: TIME_ZONE }).format(now);
}

/** "Sat, 24 Oct, 10:00 am – 1:00 pm" for a visit window (IST). */
export function formatWindow(start: string, end: string): string {
  const from = new Date(start);
  return `${dayFormatter.format(from)}, ${timeFormatter.format(from)} – ${timeFormatter.format(new Date(end))}`;
}
