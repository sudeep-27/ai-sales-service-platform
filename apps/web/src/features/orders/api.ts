/**
 * Order and payment API calls. Money is a decimal string; the UI never computes balances —
 * paid amount, balance and payment status come from the server.
 */
import { apiRequest } from "@/lib/api/client";
import type { OffsetPage } from "@/lib/api/types";

import { toApiParams, type OrderQuery } from "./query";

export type OrderStatus =
  | "confirmed"
  | "awaiting_stock"
  | "scheduled"
  | "installing"
  | "installed"
  | "closed"
  | "cancelled";

export type PaymentStatus = "unpaid" | "partially_paid" | "paid";
export type PaymentMethod = "cash" | "upi" | "bank_transfer" | "cheque" | "card" | "other";
export type OrderAction = "record_payment" | "void_payment" | "cancel" | "reserve_stock" | "close";

export interface OrderListItem {
  id: string;
  order_number: string;
  status: OrderStatus;
  payment_status: PaymentStatus;
  customer_id: string;
  customer_name: string;
  quotation_id: string | null;
  quotation_number: string | null;
  quotation_revision: number | null;
  currency: string;
  grand_total: string;
  amount_paid: string;
  balance_due: string;
  created_at: string;
  created_by_name: string | null;
}

export interface OrderItem {
  line_no: number;
  product_id: string;
  sku_snapshot: string;
  description_snapshot: string;
  quantity: string;
  unit_price: string;
  discount_percent: string;
  discount_amount: string;
  tax_rate: string;
  tax_amount: string;
  line_total: string;
  stocked: boolean;
  reserved_units: number | null;
}

export interface Payment {
  id: string;
  payment_number: string;
  order_id: string;
  amount: string;
  method: PaymentMethod;
  reference: string | null;
  received_at: string;
  status: "recorded" | "voided";
  void_reason: string | null;
  voided_at: string | null;
  created_at: string;
  recorded_by_name?: string | null;
  voided_by_name?: string | null;
}

export interface OrderDetail {
  id: string;
  order_number: string;
  quotation_id: string | null;
  customer_id: string;
  status: OrderStatus;
  cancel_reason: string | null;
  cancelled_at: string | null;
  currency: string;
  subtotal: string;
  discount_total: string;
  tax_total: string;
  grand_total: string;
  amount_paid: string;
  balance_due: string;
  created_at: string;
  version: number;
  payment_status: PaymentStatus;
  customer: {
    id: string;
    full_name: string;
    company_name: string | null;
    phone: string | null;
    email: string | null;
    gstin: string | null;
  };
  quotation_number: string | null;
  quotation_revision: number | null;
  lead_id: string | null;
  lead_number: string | null;
  created_by_name: string | null;
  cancelled_by_name: string | null;
  items: OrderItem[];
  payments: Payment[];
  actions: OrderAction[];
}

/** What staff send when recording money they have received. Never card or bank details. */
export interface PaymentInput {
  amount: string;
  method: PaymentMethod;
  reference: string | null;
  received_at: string | null;
}

const BASE = "/api/v1/orders";
const one = (id: string) => `${BASE}/${encodeURIComponent(id)}`;

export const ordersApi = {
  list: (query: OrderQuery) =>
    apiRequest<OffsetPage<OrderListItem>>(`${BASE}?${toApiParams(query).toString()}`),
  get: (id: string) => apiRequest<OrderDetail>(one(id)),
  /** The idempotency key makes a retried or double-clicked submission record only one payment. */
  recordPayment: (id: string, input: PaymentInput, idempotencyKey: string) =>
    apiRequest<Payment>(`${one(id)}/payments`, {
      method: "POST",
      json: input,
      headers: { "Idempotency-Key": idempotencyKey },
    }),
  voidPayment: (paymentId: string, reason: string) =>
    apiRequest<OrderDetail>(`/api/v1/payments/${encodeURIComponent(paymentId)}/void`, {
      method: "POST",
      json: { reason },
    }),
  cancel: (id: string, reason: string) =>
    apiRequest<OrderDetail>(`${one(id)}/cancel`, { method: "POST", json: { reason } }),
  reserveStock: (id: string) =>
    apiRequest<OrderDetail>(`${one(id)}/reserve-stock`, { method: "POST" }),
  /** Only possible once the order is installed and fully paid (checked by the server). */
  close: (id: string) => apiRequest<OrderDetail>(`${one(id)}/close`, { method: "POST" }),
};
