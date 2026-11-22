import { describe, expect, it } from "vitest";

import {
  DEFAULT_ORDER_QUERY,
  hasActiveOrderFilters,
  newIdempotencyKey,
  parseOrderQuery,
  serializeOrderQuery,
  toApiParams,
  toPaymentInput,
  validatePayment,
  type PaymentFormValues,
} from "./query";

const today = "2026-10-22";

function values(overrides: Partial<PaymentFormValues> = {}): PaymentFormValues {
  return { amount: "5000", method: "upi", reference: "", receivedOn: today, ...overrides };
}

describe("order list query", () => {
  it("parses valid values and ignores junk", () => {
    expect(
      parseOrderQuery(
        new URLSearchParams("status=awaiting_stock&payment=outstanding&sort=-balance_due&page=2"),
      ),
    ).toEqual({
      ...DEFAULT_ORDER_QUERY,
      status: "awaiting_stock",
      payment: "outstanding",
      sort: "-balance_due",
      page: 2,
    });
    expect(parseOrderQuery(new URLSearchParams("status=paid&payment=free&sort=x&page=0"))).toEqual(
      DEFAULT_ORDER_QUERY,
    );
  });

  it("keeps URLs short and always sends explicit API parameters", () => {
    expect(serializeOrderQuery(DEFAULT_ORDER_QUERY)).toBe("");
    expect(serializeOrderQuery({ ...DEFAULT_ORDER_QUERY, payment: "unpaid", q: " SO-1 " })).toBe(
      "q=SO-1&payment=unpaid",
    );
    expect(
      Object.fromEntries(toApiParams({ ...DEFAULT_ORDER_QUERY, sort: "-balance_due" })),
    ).toEqual({
      status: "open",
      payment: "any",
      sort: "balance_due",
      dir: "desc",
      page: "1",
      page_size: "20",
    });
    expect(hasActiveOrderFilters(DEFAULT_ORDER_QUERY)).toBe(false);
    expect(hasActiveOrderFilters({ ...DEFAULT_ORDER_QUERY, status: "all" })).toBe(true);
  });
});

describe("payment form", () => {
  it("accepts a valid payment up to the balance", () => {
    expect(validatePayment(values(), "196840.00", today)).toEqual({});
    expect(validatePayment(values({ amount: "196840.00" }), "196840.00", today)).toEqual({});
    expect(validatePayment(values({ amount: "1,96,840" }), "196840.00", today)).toEqual({});
  });

  it("rejects bad amounts, missing method and future dates", () => {
    const errors = validatePayment(
      values({ amount: "196840.01", method: "", receivedOn: "2026-10-23" }),
      "196840.00",
      today,
    );
    expect(Object.keys(errors).sort()).toEqual(["amount", "method", "receivedOn"]);
    expect(validatePayment(values({ amount: "0" }), "100.00", today).amount).toBeDefined();
    expect(validatePayment(values({ amount: "12.345" }), "100.00", today).amount).toBeDefined();
    expect(validatePayment(values({ amount: "-5" }), "100.00", today).amount).toBeDefined();
    expect(
      validatePayment(values({ reference: "x".repeat(121) }), "100000.00", today).reference,
    ).toBeDefined();
  });

  it("lets the server stamp today's payments and dates older ones at noon IST", () => {
    expect(toPaymentInput(values({ reference: "  UPI-1 " }), today)).toEqual({
      amount: "5000",
      method: "upi",
      reference: "UPI-1",
      received_at: null,
    });
    expect(toPaymentInput(values({ receivedOn: "2026-10-20" }), today).received_at).toBe(
      "2026-10-20T06:30:00.000Z",
    );
  });

  it("makes idempotency keys the server accepts", () => {
    const key = newIdempotencyKey(() => "0190a3c4-7d1e-7a2b-9c3d-4e5f6a7b8c9d");
    expect(key).toBe("pay-0190a3c4-7d1e-7a2b-9c3d-4e5f6a7b8c9d");
    expect(key.length >= 8 && key.length <= 100).toBe(true);
  });
});
