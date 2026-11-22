/**
 * Jobs and installed-product filters (kept in the URL), booking-form rules and the
 * completion payload. Pure functions, unit-tested. The server re-checks everything.
 */

// ------------------------------------------------------------------ jobs list

export const JOB_VIEWS = ["open", "today", "history", "all"] as const;
export type JobView = (typeof JOB_VIEWS)[number];

export const JOB_VIEW_LABELS: Record<JobView, string> = {
  open: "Open",
  today: "Today",
  history: "Finished",
  all: "Everything",
};

export interface JobsQuery {
  view: JobView;
  q: string;
  /** Technician user id, or "" for everyone. */
  technician: string;
  page: number;
  pageSize: number;
}

export const DEFAULT_JOBS_QUERY: JobsQuery = {
  view: "open",
  q: "",
  technician: "",
  page: 1,
  pageSize: 20,
};

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function oneOf<T extends string>(list: readonly T[], value: string | null, fallback: T): T {
  return value !== null && (list as readonly string[]).includes(value) ? (value as T) : fallback;
}

function pageOf(params: URLSearchParams): number {
  const page = Number.parseInt(params.get("page") ?? "", 10);
  return Number.isFinite(page) && page > 0 && page <= 10_000 ? page : 1;
}

export function parseJobsQuery(params: URLSearchParams): JobsQuery {
  const technician = params.get("technician") ?? "";
  return {
    view: oneOf(JOB_VIEWS, params.get("view"), DEFAULT_JOBS_QUERY.view),
    q: (params.get("q") ?? "").slice(0, 100),
    technician: UUID.test(technician) ? technician : "",
    page: pageOf(params),
    pageSize: DEFAULT_JOBS_QUERY.pageSize,
  };
}

export function serializeJobsQuery(query: JobsQuery): string {
  const params = new URLSearchParams();
  if (query.view !== DEFAULT_JOBS_QUERY.view) params.set("view", query.view);
  if (query.q.trim()) params.set("q", query.q.trim());
  if (query.technician) params.set("technician", query.technician);
  if (query.page > 1) params.set("page", String(query.page));
  return params.toString();
}

/** `today` is the IST calendar day (YYYY-MM-DD). */
export function toVisitApiParams(query: JobsQuery, today: string): URLSearchParams {
  const params = new URLSearchParams();
  if (query.q.trim()) params.set("q", query.q.trim());
  if (query.technician) params.set("technician_id", query.technician);
  switch (query.view) {
    case "open": // overdue first, then upcoming
      params.set("status", "open");
      params.set("dir", "asc");
      break;
    case "today":
      params.set("status", "all");
      params.set("from", today);
      params.set("to", today);
      params.set("dir", "asc");
      break;
    case "history":
      params.set("status", "finished");
      params.set("dir", "desc");
      break;
    case "all":
      params.set("status", "all");
      params.set("dir", "desc");
      break;
  }
  params.set("sort", "scheduled_start");
  params.set("page", String(query.page));
  params.set("page_size", String(query.pageSize));
  return params;
}

export function hasActiveJobFilters(query: JobsQuery): boolean {
  return query.q.trim() !== "" || query.technician !== "" || query.view !== DEFAULT_JOBS_QUERY.view;
}

// ------------------------------------------------------------------ booking form

export const DURATION_OPTIONS: { minutes: number; label: string }[] = [
  { minutes: 30, label: "30 minutes" },
  { minutes: 60, label: "1 hour" },
  { minutes: 90, label: "1½ hours" },
  { minutes: 120, label: "2 hours" },
  { minutes: 180, label: "3 hours" },
  { minutes: 240, label: "4 hours" },
  { minutes: 360, label: "6 hours" },
  { minutes: 480, label: "8 hours" },
  { minutes: 720, label: "12 hours" },
];

export interface ScheduleFormValues {
  /** IST calendar day, YYYY-MM-DD. */
  date: string;
  /** IST time of day, HH:MM (24-hour). */
  time: string;
  durationMinutes: number;
  technicianIds: string[];
  siteAddress: string;
  contactPhone: string;
  instructions: string;
}

export type ScheduleFormErrors = Partial<Record<keyof ScheduleFormValues, string>>;

const DATE = /^\d{4}-\d{2}-\d{2}$/;
const TIME = /^([01]\d|2[0-3]):[0-5]\d$/;
const INDIAN_MOBILE = /^(?:\+91|91|0)?[6-9]\d{9}$/;
const CLOCK_TOLERANCE_MS = 5 * 60_000;
const MAX_CREW = 5;

/** The visit window as ISO timestamps; the inputs are read as Indian Standard Time. */
export function toWindow(
  date: string,
  time: string,
  durationMinutes: number,
): { start: string; end: string } | null {
  if (!DATE.test(date) || !TIME.test(time)) return null;
  const start = new Date(`${date}T${time}:00+05:30`);
  if (Number.isNaN(start.getTime())) return null;
  return {
    start: start.toISOString(),
    end: new Date(start.getTime() + durationMinutes * 60_000).toISOString(),
  };
}

const istTime = new Intl.DateTimeFormat("en-GB", {
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
  timeZone: "Asia/Kolkata",
});
const istDate = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" });

/** Pre-fill the form from an existing visit (for rescheduling). */
export function formFromWindow(
  start: string,
  end: string,
): Pick<ScheduleFormValues, "date" | "time" | "durationMinutes"> {
  const from = new Date(start);
  const minutes = Math.round((new Date(end).getTime() - from.getTime()) / 60_000);
  return { date: istDate.format(from), time: istTime.format(from), durationMinutes: minutes };
}

export function validateSchedule(
  values: ScheduleFormValues,
  now: Date,
  mode: "book" | "reschedule",
  { addressRequired = true }: { addressRequired?: boolean } = {},
): ScheduleFormErrors {
  const errors: ScheduleFormErrors = {};
  const window = toWindow(values.date, values.time, values.durationMinutes);
  if (!DATE.test(values.date)) errors.date = "Choose the day of the visit.";
  if (!TIME.test(values.time)) errors.time = "Choose a start time.";
  else if (window && new Date(window.start).getTime() < now.getTime() - CLOCK_TOLERANCE_MS)
    errors.time = "Choose a time in the future.";
  if (!DURATION_OPTIONS.some((d) => d.minutes === values.durationMinutes))
    errors.durationMinutes = "Choose how long the visit takes.";
  if (values.technicianIds.length === 0) errors.technicianIds = "Choose at least one technician.";
  else if (values.technicianIds.length > MAX_CREW)
    errors.technicianIds = `At most ${MAX_CREW} technicians per visit.`;
  if (mode === "book") {
    const address = values.siteAddress.trim();
    if (address.length === 0 && !addressRequired) {
      // the server uses the address where the product is installed
    } else if (address.length < 5) errors.siteAddress = "Enter the address of the visit.";
    else if (address.length > 300) errors.siteAddress = "Keep the address under 300 characters.";
    const phone = values.contactPhone.replace(/[\s()-]/g, "");
    if (phone && !INDIAN_MOBILE.test(phone))
      errors.contactPhone = "Enter a 10-digit Indian mobile number.";
    if (values.instructions.trim().length > 1000)
      errors.instructions = "Keep instructions under 1000 characters.";
  }
  return errors;
}

// ------------------------------------------------------------------ completion

/** Serial numbers typed one per line (or separated by commas). */
export function parseSerials(text: string): string[] {
  return text
    .split(/[\n,;]+/)
    .map((s) => s.trim())
    .filter(Boolean);
}

export interface CompletionLine {
  line_no: number;
  units: number;
  stocked: boolean;
}

export interface CompletionProblems {
  checklist?: string;
  serials: Record<number, string>;
}

export function completionProblems(
  labels: readonly string[],
  checked: Readonly<Record<string, boolean>>,
  lines: readonly CompletionLine[],
  serialText: Readonly<Record<number, string>>,
): CompletionProblems {
  const problems: CompletionProblems = { serials: {} };
  if (!labels.every((label) => checked[label]))
    problems.checklist =
      "Tick every step. If something could not be finished, use “Needs another visit” instead.";
  for (const line of lines) {
    if (!line.stocked) continue;
    const serials = parseSerials(serialText[line.line_no] ?? "");
    if (serials.length > line.units)
      problems.serials[line.line_no] = `This line has only ${line.units} unit(s).`;
    else if (new Set(serials.map((s) => s.toUpperCase())).size !== serials.length)
      problems.serials[line.line_no] = "The same serial number is entered twice.";
  }
  return problems;
}

export function hasCompletionProblems(problems: CompletionProblems): boolean {
  return Boolean(problems.checklist) || Object.keys(problems.serials).length > 0;
}

export function toCompletionInput(
  version: number,
  labels: readonly string[],
  checked: Readonly<Record<string, boolean>>,
  lines: readonly CompletionLine[],
  serialText: Readonly<Record<number, string>>,
  notes: string,
): {
  version: number;
  checklist: { label: string; done: boolean }[];
  notes: string | null;
  serials: { line_no: number; serial_numbers: string[] }[];
} {
  return {
    version,
    checklist: labels.map((label) => ({ label, done: Boolean(checked[label]) })),
    notes: notes.trim() || null,
    serials: lines
      .filter((line) => line.stocked)
      .map((line) => ({
        line_no: line.line_no,
        serial_numbers: parseSerials(serialText[line.line_no] ?? ""),
      }))
      .filter((entry) => entry.serial_numbers.length > 0),
  };
}

// ------------------------------------------------------------------ installed products

export const WARRANTY_FILTERS = ["any", "active", "expired", "none"] as const;
export type WarrantyFilter = (typeof WARRANTY_FILTERS)[number];

export const WARRANTY_FILTER_LABELS: Record<WarrantyFilter, string> = {
  any: "Any warranty status",
  active: "Under warranty",
  expired: "Warranty expired",
  none: "No warranty",
};

export interface AssetQuery {
  q: string;
  warranty: WarrantyFilter;
  page: number;
  pageSize: number;
}

export const DEFAULT_ASSET_QUERY: AssetQuery = { q: "", warranty: "any", page: 1, pageSize: 20 };

export function parseAssetQuery(params: URLSearchParams): AssetQuery {
  return {
    q: (params.get("q") ?? "").slice(0, 100),
    warranty: oneOf(WARRANTY_FILTERS, params.get("warranty"), DEFAULT_ASSET_QUERY.warranty),
    page: pageOf(params),
    pageSize: DEFAULT_ASSET_QUERY.pageSize,
  };
}

export function serializeAssetQuery(query: AssetQuery): string {
  const params = new URLSearchParams();
  if (query.q.trim()) params.set("q", query.q.trim());
  if (query.warranty !== DEFAULT_ASSET_QUERY.warranty) params.set("warranty", query.warranty);
  if (query.page > 1) params.set("page", String(query.page));
  return params.toString();
}

export function toAssetApiParams(query: AssetQuery): URLSearchParams {
  const params = new URLSearchParams();
  if (query.q.trim()) params.set("q", query.q.trim());
  params.set("warranty", query.warranty);
  params.set("page", String(query.page));
  params.set("page_size", String(query.pageSize));
  return params;
}

/** Badge status for a warranty state (colours live in StatusBadge). */
export function warrantyBadge(state: "active" | "expired" | "none"): string {
  return state === "active"
    ? "under_warranty"
    : state === "expired"
      ? "warranty_expired"
      : "no_warranty";
}
