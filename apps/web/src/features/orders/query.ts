/**
 * Order list filters (kept in the URL) and payment-form rules. Pure functions, unit-tested.
 */
import { toPaise } from "@/lib/money";

import type { PaymentInput, PaymentMethod } from "./api";

export const ORDER_STATUS_FILTERS = [
  "open",
  "confirmed",
  "awaiting_stock",
  "scheduled",
  "installing",
  "installed",
  "closed",
  "cancelled",
  "all",
] as const;
export type OrderStatusFilter = (typeof ORDER_STATUS_FILTERS)[number];

export const ORDER_STATUS_LABELS: Record<OrderStatusFilter, string> = {
  open: "Open (in progress)",
  confirmed: "Confirmed",
  awaiting_stock: "Awaiting stock",
  scheduled: "Installation scheduled",
  installing: "Installing",
  installed: "Installed",
  closed: "Closed",
  cancelled: "Cancelled",
  all: "Everything",
};

export const PAYMENT_FILTERS = ["any", "outstanding", "unpaid", "partially_paid", "paid"] as const;
export type PaymentFilter = (typeof PAYMENT_FILTERS)[number];

export const PAYMENT_FILTER_LABELS: Record<PaymentFilter, string> = {
  any: "Any payment status",
  outstanding: "Money still due",
  unpaid: "Nothing paid yet",
  partially_paid: "Part paid",
  paid: "Fully paid",
};

export const ORDER_SORTS = ["-created_at", "created_at", "-balance_due", "-grand_total"] as const;
export type OrderSort = (typeof ORDER_SORTS)[number];

export const ORDER_SORT_LABELS: Record<OrderSort, string> = {
  "-created_at": "Newest first",
  created_at: "Oldest first",
  "-balance_due": "Most money due",
  "-grand_total": "Highest total",
};

export const PAYMENT_METHOD_LABELS: Record<PaymentMethod, string> = {
  upi: "UPI",
  bank_transfer: "Bank transfer",
  cash: "Cash",
  cheque: "Cheque",
  card: "Card (on a machine)",
  other: "Other",
};

export interface OrderQuery {
  q: string;
  status: OrderStatusFilter;
  payment: PaymentFilter;
  sort: OrderSort;
  page: number;
  pageSize: number;
}

export const DEFAULT_ORDER_QUERY: OrderQuery = {
  q: "",
  status: "open",
  payment: "any",
  sort: "-created_at",
  page: 1,
  pageSize: 20,
};

function oneOf<T extends string>(list: readonly T[], value: string | null, fallback: T): T {
  return value !== null && (list as readonly string[]).includes(value) ? (value as T) : fallback;
}

export function parseOrderQuery(params: URLSearchParams): OrderQuery {
  const page = Number.parseInt(params.get("page") ?? "", 10);
  return {
    q: (params.get("q") ?? "").slice(0, 100),
    status: oneOf(ORDER_STATUS_FILTERS, params.get("status"), DEFAULT_ORDER_QUERY.status),
    payment: oneOf(PAYMENT_FILTERS, params.get("payment"), DEFAULT_ORDER_QUERY.payment),
    sort: oneOf(ORDER_SORTS, params.get("sort"), DEFAULT_ORDER_QUERY.sort),
    page: Number.isFinite(page) && page > 0 && page <= 10_000 ? page : 1,
    pageSize: DEFAULT_ORDER_QUERY.pageSize,
  };
}

export function serializeOrderQuery(query: OrderQuery): string {
  const params = new URLSearchParams();
  if (query.q.trim()) params.set("q", query.q.trim());
  if (query.status !== DEFAULT_ORDER_QUERY.status) params.set("status", query.status);
  if (query.payment !== DEFAULT_ORDER_QUERY.payment) params.set("payment", query.payment);
  if (query.sort !== DEFAULT_ORDER_QUERY.sort) params.set("sort", query.sort);
  if (query.page > 1) params.set("page", String(query.page));
  return params.toString();
}

export function toApiParams(query: OrderQuery): URLSearchParams {
  const params = new URLSearchParams();
  if (query.q.trim()) params.set("q", query.q.trim());
  params.set("status", query.status);
  params.set("payment", query.payment);
  const descending = query.sort.startsWith("-");
  params.set("sort", descending ? query.sort.slice(1) : query.sort);
  params.set("dir", descending ? "desc" : "asc");
  params.set("page", String(query.page));
  params.set("page_size", String(query.pageSize));
  return params;
}

export function hasActiveOrderFilters(query: OrderQuery): boolean {
  return (
    query.q.trim() !== "" ||
    query.status !== DEFAULT_ORDER_QUERY.status ||
    query.payment !== DEFAULT_ORDER_QUERY.payment
  );
}

// ------------------------------------------------------------------ payment form

export interface PaymentFormValues {
  amount: string;
  method: PaymentMethod | "";
  reference: string;
  /** IST calendar day, YYYY-MM-DD. */
  receivedOn: string;
}

export type PaymentFormErrors = Partial<Record<keyof PaymentFormValues, string>>;

const MONEY = /^\d{1,10}(?:\.\d{1,2})?$/;
const DATE = /^\d{4}-\d{2}-\d{2}$/;

/**
 * `balanceDue` comes from the server and is only used to warn early; the server checks the
 * amount again when the payment is recorded.
 */
export function validatePayment(
  values: PaymentFormValues,
  balanceDue: string,
  today: string,
): PaymentFormErrors {
  const errors: PaymentFormErrors = {};
  const amount = values.amount.trim().replaceAll(",", "");
  if (!amount) errors.amount = "Enter the amount received.";
  else if (!MONEY.test(amount))
    errors.amount = "Enter rupees, or rupees and paise (e.g. 25000 or 25000.50).";
  else if (toPaise(amount) <= 0n) errors.amount = "The amount must be more than zero.";
  else if (toPaise(amount) > toPaise(balanceDue))
    errors.amount = "This is more than the balance due.";
  if (!values.method) errors.method = "Choose how the money was paid.";
  if (values.reference.trim().length > 120)
    errors.reference = "Keep the reference under 120 characters.";
  if (!DATE.test(values.receivedOn)) errors.receivedOn = "Enter the date the money was received.";
  else if (values.receivedOn > today) errors.receivedOn = "The date cannot be in the future.";
  return errors;
}

/** Payments received today are stamped "now" by the server; earlier days at noon IST. */
export function toPaymentInput(values: PaymentFormValues, today: string): PaymentInput {
  return {
    amount: values.amount.trim().replaceAll(",", ""),
    method: values.method as PaymentMethod,
    reference: values.reference.trim() || null,
    received_at:
      values.receivedOn === today
        ? null
        : new Date(`${values.receivedOn}T12:00:00+05:30`).toISOString(),
  };
}

/** A new key per payment attempt; reused if the same submission is retried. */
export function newIdempotencyKey(random: () => string = () => crypto.randomUUID()): string {
  return `pay-${random()}`;
}
