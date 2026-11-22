import { describe, expect, it } from "vitest";

import { notificationGroup, safeLink } from "./api";

describe("notificationGroup", () => {
  it("groups every kind the server sends", () => {
    expect(notificationGroup("low_stock")).toBe("stock");
    expect(notificationGroup("order_stock_reserved")).toBe("stock");
    expect(notificationGroup("quotation_approval")).toBe("sales");
    expect(notificationGroup("payment_recorded")).toBe("sales");
    expect(notificationGroup("quote_requested")).toBe("sales");
    expect(notificationGroup("visit_scheduled")).toBe("service");
    expect(notificationGroup("ticket_assigned")).toBe("service");
    expect(notificationGroup("feedback_low")).toBe("feedback");
  });

  it("treats unknown kinds as other", () => {
    expect(notificationGroup("something_new")).toBe("other");
  });
});

describe("safeLink", () => {
  it("allows app paths only", () => {
    expect(safeLink("/app/orders/1")).toBe("/app/orders/1");
    expect(safeLink("https://example.com")).toBeNull();
    expect(safeLink("//evil.example/app")).toBeNull();
    expect(safeLink(null)).toBeNull();
  });
});
