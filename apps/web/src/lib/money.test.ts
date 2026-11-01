import { describe, expect, it } from "vitest";

import { fromPaise, sumMoney, toPaise } from "./money";

describe("money", () => {
  it("adds decimal amounts exactly (no floating-point drift)", () => {
    expect(sumMoney(["0.10", "0.20"])).toBe("0.30");
    expect(sumMoney(["185000.00", null, "99.99", "0.01"])).toBe("185100.00");
  });

  it("round-trips paise", () => {
    expect(toPaise("12.5")).toBe(1250n);
    expect(fromPaise(-1999n)).toBe("-19.99");
    expect(() => toPaise("12.345")).toThrow("Invalid money amount");
  });
});
