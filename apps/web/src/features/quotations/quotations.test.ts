import { describe, expect, it } from "vitest";

import { formatMoney } from "@/lib/format";

import type { QuotationItem } from "./api";
import {
  addProduct,
  discountError,
  hasErrors,
  linesFromItems,
  previewableLines,
  quantityError,
  toLineInputs,
  trimDecimal,
  validateQuotationForm,
  type LineDraft,
  type QuotationFormValues,
} from "./form-model";
import {
  DEFAULT_QUOTATION_QUERY,
  displayStatus,
  hasActiveQuotationFilters,
  parseQuotationQuery,
  quotationLabel,
  serializeQuotationQuery,
  toApiParams,
} from "./query";

const UUID = "0190a3c4-7d1e-7a2b-9c3d-4e5f6a7b8c9d";

function line(overrides: Partial<LineDraft> = {}): LineDraft {
  return {
    key: "k1",
    productId: UUID,
    sku: "SOL-KIT-3KW",
    name: "3 kW kit",
    quantity: "1",
    discountPercent: "",
    ...overrides,
  };
}

function form(overrides: Partial<QuotationFormValues> = {}): QuotationFormValues {
  return { customerId: UUID, validUntil: "", notes: "", lines: [line()], ...overrides };
}

describe("quotation list query", () => {
  it("parses only valid values from the URL", () => {
    const query = parseQuotationQuery(
      new URLSearchParams(
        "q=Ravi&status=sent&sort=-grand_total&page=3&customer_id=bad&lead_id=" + UUID,
      ),
    );
    expect(query).toMatchObject({
      q: "Ravi",
      status: "sent",
      sort: "-grand_total",
      page: 3,
      customerId: null,
      leadId: UUID,
    });
    const junk = parseQuotationQuery(new URLSearchParams("status=hacked&sort=price;drop&page=-2"));
    expect(junk).toEqual(DEFAULT_QUOTATION_QUERY);
  });

  it("keeps URLs short and round-trips", () => {
    expect(serializeQuotationQuery(DEFAULT_QUOTATION_QUERY)).toBe("");
    const query = {
      ...DEFAULT_QUOTATION_QUERY,
      q: " QT-2026 ",
      status: "expired" as const,
      page: 2,
    };
    const url = serializeQuotationQuery(query);
    expect(url).toBe("q=QT-2026&status=expired&page=2");
    expect(parseQuotationQuery(new URLSearchParams(url))).toEqual({ ...query, q: "QT-2026" });
  });

  it("always sends explicit status, sort direction and paging to the API", () => {
    const params = toApiParams({ ...DEFAULT_QUOTATION_QUERY, sort: "valid_until" });
    expect(Object.fromEntries(params)).toEqual({
      status: "active",
      sort: "valid_until",
      dir: "asc",
      page: "1",
      page_size: "20",
    });
    expect(toApiParams(DEFAULT_QUOTATION_QUERY).get("dir")).toBe("desc");
    expect(toApiParams(DEFAULT_QUOTATION_QUERY).get("sort")).toBe("created_at");
  });

  it("knows when filters are active", () => {
    expect(hasActiveQuotationFilters(DEFAULT_QUOTATION_QUERY)).toBe(false);
    expect(hasActiveQuotationFilters({ ...DEFAULT_QUOTATION_QUERY, leadId: UUID })).toBe(true);
  });

  it("shows sent-but-expired quotations as expired and labels revisions", () => {
    expect(displayStatus("sent", true)).toBe("expired");
    expect(displayStatus("sent", false)).toBe("sent");
    expect(quotationLabel("QT-2026-00012", 1)).toBe("QT-2026-00012");
    expect(quotationLabel("QT-2026-00012", 3)).toBe("QT-2026-00012 · rev 3");
  });
});

describe("quotation form", () => {
  const today = "2026-10-21";

  it("accepts a complete form", () => {
    expect(hasErrors(validateQuotationForm(form(), today))).toBe(false);
  });

  it("requires a customer and at least one line", () => {
    const errors = validateQuotationForm(form({ customerId: null, lines: [] }), today);
    expect(errors.customer).toBeDefined();
    expect(errors.lines).toBeDefined();
  });

  it("rejects past validity dates and over-long notes", () => {
    const errors = validateQuotationForm(
      form({ validUntil: "2026-10-20", notes: "x".repeat(2001) }),
      today,
    );
    expect(errors.validUntil).toMatch(/past/);
    expect(errors.notes).toBeDefined();
    expect(validateQuotationForm(form({ validUntil: today }), today).validUntil).toBeUndefined();
  });

  it("validates quantities and discounts per line", () => {
    expect(quantityError("")).toBeDefined();
    expect(quantityError("0")).toBeDefined();
    expect(quantityError("1.2345")).toBeDefined();
    expect(quantityError("10001")).toBeDefined();
    expect(quantityError("abc")).toBeDefined();
    expect(quantityError("2.5")).toBeUndefined();
    expect(discountError("")).toBeUndefined();
    expect(discountError("7.5")).toBeUndefined();
    expect(discountError("100.01")).toBeDefined();
    expect(discountError("-5")).toBeDefined();
    expect(discountError("5.555")).toBeDefined();
    const errors = validateQuotationForm(
      form({ lines: [line({ quantity: "0", discountPercent: "120" })] }),
      today,
    );
    expect(errors.lineErrors.k1).toEqual({
      quantity: expect.any(String),
      discountPercent: expect.any(String),
    });
  });

  it("sends products, quantities and discounts only — never prices", () => {
    const inputs = toLineInputs([line({ quantity: " 2 ", discountPercent: "" })]);
    expect(inputs).toEqual([{ product_id: UUID, quantity: "2", discount_percent: "0" }]);
    expect(Object.keys(inputs[0] ?? {}).sort()).toEqual([
      "discount_percent",
      "product_id",
      "quantity",
    ]);
  });

  it("previews only when every line is valid", () => {
    expect(previewableLines([])).toBeNull();
    expect(previewableLines([line(), line({ key: "k2", quantity: "" })])).toBeNull();
    expect(previewableLines([line()])).toEqual([
      { product_id: UUID, quantity: "1", discount_percent: "0" },
    ]);
  });

  it("adds a product or bumps the quantity of an existing line", () => {
    let n = 0;
    const key = () => `n${++n}`;
    const product = { id: UUID, sku: "SOL-KIT-3KW", name: "3 kW kit" };
    const once = addProduct([], product, key);
    expect(once).toHaveLength(1);
    const twice = addProduct(once, product, key);
    expect(twice).toHaveLength(1);
    expect(twice[0]?.quantity).toBe("2");
    const fractional = addProduct([line({ quantity: "1.5" })], product, key);
    expect(fractional).toHaveLength(2);
  });

  it("loads lines from a saved quotation without trailing zeros", () => {
    const item: QuotationItem = {
      line_no: 1,
      product_id: UUID,
      sku_snapshot: "SOL-KIT-3KW",
      description_snapshot: "3 kW kit",
      quantity: "2.000",
      unit_price: "185000.00",
      discount_percent: "7.50",
      discount_amount: "27750.00",
      tax_rate: "12.00",
      tax_amount: "41070.00",
      line_total: "383320.00",
    };
    const [loaded] = linesFromItems([item]);
    expect(loaded).toMatchObject({
      key: "saved-1",
      quantity: "2",
      discountPercent: "7.5",
      sku: "SOL-KIT-3KW",
    });
    expect(linesFromItems([{ ...item, discount_percent: "0.00" }])[0]?.discountPercent).toBe("");
    expect(trimDecimal("10")).toBe("10");
    expect(trimDecimal("0.00")).toBe("0");
  });
});

describe("exact money display", () => {
  it("shows paise on quotation documents", () => {
    expect(formatMoney("196840.50", { exact: true })).toBe("₹1,96,840.50");
    expect(formatMoney("196840.50")).toBe("₹1,96,841");
  });
});
