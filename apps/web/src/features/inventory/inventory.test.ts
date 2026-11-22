import { describe, expect, it } from "vitest";

import { parseInventoryState, serializeInventoryState, validateStockChange } from "./query";

const PRODUCT = "0192f7a0-0000-7000-8000-0000000000aa";

describe("inventory URL state", () => {
  it("opens a product's history from an alert link", () => {
    const state = parseInventoryState(new URLSearchParams(`product=${PRODUCT}`));
    expect(state.view).toBe("movements");
    expect(state.movements.productId).toBe(PRODUCT);
    expect(serializeInventoryState(state)).toBe(`view=movements&product=${PRODUCT}`);
  });

  it("round-trips stock filters and rejects junk", () => {
    const state = parseInventoryState(
      new URLSearchParams("status=low&sort=-available&page=2&q=panel"),
    );
    expect(state.stock).toEqual({
      q: "panel",
      status: "low",
      sort: "-available",
      page: 2,
      pageSize: 25,
    });
    expect(serializeInventoryState(state)).toBe("q=panel&status=low&sort=-available&page=2");
    const junk = parseInventoryState(
      new URLSearchParams("status=empty&sort=price&page=abc&product=../../x"),
    );
    expect(junk.view).toBe("stock");
    expect(junk.stock.status).toBe("all");
    expect(junk.stock.sort).toBe("name");
    expect(junk.movements.productId).toBeNull();
  });
});

describe("stock change validation", () => {
  const base = { locationId: "loc", quantity: "5", reason: "" };

  it("accepts receipts without a reason and requires one for adjustments", () => {
    expect(validateStockChange("receipt", base)).toEqual({});
    expect(Object.keys(validateStockChange("adjustment", { ...base, quantity: "-2" }))).toEqual([
      "reason",
    ]);
    expect(
      validateStockChange("adjustment", { ...base, quantity: "-2", reason: "Damaged" }),
    ).toEqual({});
  });

  it("rejects zero, negative receipts, decimals and missing locations", () => {
    expect(Object.keys(validateStockChange("receipt", { ...base, quantity: "-1" }))).toEqual([
      "quantity",
    ]);
    expect(
      Object.keys(validateStockChange("adjustment", { ...base, quantity: "0", reason: "Count" })),
    ).toEqual(["quantity"]);
    expect(Object.keys(validateStockChange("receipt", { ...base, quantity: "1.5" }))).toEqual([
      "quantity",
    ]);
    expect(Object.keys(validateStockChange("receipt", { ...base, locationId: "" }))).toEqual([
      "locationId",
    ]);
  });
});
