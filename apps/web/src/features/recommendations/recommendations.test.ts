import { describe, expect, it } from "vitest";

import { runListParams, type Questionnaire, type RunDetail } from "./api";
import {
  answerSummary,
  cleanNumber,
  factorPoints,
  initialAnswers,
  pickQuotedProduct,
  quotationHref,
  recommendHref,
  scorePercent,
  serverFieldErrors,
  toRunInputs,
  validateAnswers,
  weightPercent,
} from "./form-model";

const solar: Questionnaire = {
  category: "solar",
  category_name: "Solar",
  title: "Rooftop solar",
  intro: "Tell us about your electricity use.",
  one_of: [["monthly_units_kwh", "monthly_bill_inr"]],
  questions: [
    {
      key: "monthly_units_kwh",
      label: "Monthly electricity use",
      type: "number",
      required: false,
      unit: "units (kWh)",
      help: null,
      options: [],
      default: null,
      minimum: 10,
      maximum: 100000,
    },
    {
      key: "monthly_bill_inr",
      label: "Or: average monthly bill",
      type: "money",
      required: false,
      unit: "₹",
      help: null,
      options: [],
      default: null,
      minimum: 100,
      maximum: 10000000,
    },
    {
      key: "supply_phase",
      label: "Electricity connection",
      type: "select",
      required: true,
      unit: null,
      help: null,
      options: [
        { value: "single", label: "Single phase" },
        { value: "three", label: "Three phase" },
      ],
      default: "single",
      minimum: null,
      maximum: null,
    },
    {
      key: "backup_hours",
      label: "Battery backup needed",
      type: "number",
      required: false,
      unit: "hours",
      help: null,
      options: [],
      default: 0,
      minimum: 0,
      maximum: 24,
    },
    {
      key: "entry_points",
      label: "Entrances",
      type: "integer",
      required: false,
      unit: null,
      help: null,
      options: [],
      default: null,
      minimum: 0,
      maximum: 50,
    },
    {
      key: "outdoor",
      label: "Cover the outside too",
      type: "boolean",
      required: false,
      unit: null,
      help: null,
      options: [],
      default: true,
      minimum: null,
      maximum: null,
    },
  ],
};

describe("questionnaire answers", () => {
  it("starts from the server's defaults", () => {
    expect(initialAnswers(solar)).toEqual({
      monthly_units_kwh: "",
      monthly_bill_inr: "",
      supply_phase: "single",
      backup_hours: "0",
      entry_points: "",
      outdoor: true,
    });
  });

  it("needs units or a bill", () => {
    const errors = validateAnswers(solar, initialAnswers(solar));
    expect(errors.monthly_units_kwh).toContain("monthly electricity use / or: average monthly bill");
    const ok = validateAnswers(solar, { ...initialAnswers(solar), monthly_bill_inr: "2,500" });
    expect(ok).toEqual({});
  });

  it("checks types and limits", () => {
    const answers = {
      ...initialAnswers(solar),
      monthly_units_kwh: "5",
      monthly_bill_inr: "12.345",
      supply_phase: "",
      backup_hours: "abc",
      entry_points: "2.5",
    };
    const errors = validateAnswers(solar, answers);
    expect(errors.monthly_units_kwh).toBe("Enter at least 10 units (kWh).");
    expect(errors.monthly_bill_inr).toBe("Enter an amount in rupees, like 150000.");
    expect(errors.supply_phase).toBe("Electricity connection is required.");
    expect(errors.backup_hours).toBe("Enter a number.");
    expect(errors.entry_points).toBe("Enter a whole number.");
  });

  it("sends numbers as numbers, money as strings and leaves empty answers out", () => {
    const inputs = toRunInputs(solar, {
      ...initialAnswers(solar),
      monthly_units_kwh: "1,200",
      monthly_bill_inr: "",
      entry_points: "3",
      outdoor: false,
    });
    expect(inputs).toEqual({
      monthly_units_kwh: 1200,
      supply_phase: "single",
      backup_hours: 0,
      entry_points: 3,
      outdoor: false,
    });
    expect(toRunInputs(solar, { ...initialAnswers(solar), monthly_bill_inr: "1,85,000" }).monthly_bill_inr).toBe(
      "185000",
    );
    expect(cleanNumber(" 1,85,000 ")).toBe("185000");
  });

  it("maps server field errors onto questions", () => {
    expect(
      serverFieldErrors([
        { field: "inputs.supply_phase", message: "Input should be 'single' or 'three'" },
        { field: "inputs.supply_phase", message: "second message is ignored" },
        { field: "lead_id", message: "bad" },
      ]),
    ).toEqual({ supply_phase: "Input should be 'single' or 'three'", lead_id: "bad" });
  });
});

describe("showing a run", () => {
  it("formats scores and points", () => {
    expect(scorePercent(0.931)).toBe(93);
    expect(scorePercent(1.2)).toBe(100);
    expect(weightPercent(0.35)).toBe(35);
    const factor = { key: "capacity", label: "Size fit", weight: 0.35, raw: "3 kW", normalised: 1, contribution: 0.35, sentence: "" };
    expect(factorPoints(factor)).toBe("35");
    expect(factorPoints({ ...factor, contribution: 0.304 })).toBe("30.4");
  });

  it("summarises the answers in words", () => {
    expect(
      answerSummary(solar, { monthly_units_kwh: 300, supply_phase: "three", monthly_bill_inr: "185000", outdoor: false }),
    ).toEqual([
      { label: "Monthly electricity use", value: "300 units (kWh)" },
      { label: "Or: average monthly bill", value: "₹1,85,000" },
      { label: "Electricity connection", value: "Three phase" },
      { label: "Cover the outside too", value: "No" },
    ]);
    expect(answerSummary(undefined, { a: 1 })).toEqual([]);
  });

  it("builds links for quotations and new recommendations", () => {
    expect(quotationHref({ id: "r1" })).toBe("/app/quotations/new?recommendation=r1");
    expect(quotationHref({ id: "r1" }, "p2")).toBe("/app/quotations/new?recommendation=r1&product=p2");
    expect(recommendHref()).toBe("/app/recommend");
    expect(recommendHref({ leadId: "l1", customerId: "c1" })).toBe("/app/recommend?lead=l1");
    expect(recommendHref({ customerId: "c1" })).toBe("/app/recommend?customer=c1");
    expect(runListParams({ leadId: "l1" }).toString()).toBe("lead_id=l1&page=1&page_size=20");
  });

  it("starts a quotation with the chosen or best product", () => {
    const rec = (id: string, rank: number) => ({
      product_id: id,
      sku: `SKU-${id}`,
      name: `Product ${id}`,
      rank,
      total_score: 0.9,
      price: "1000.00",
      headline: "",
      factors: [],
      warnings: [],
    });
    const run: Pick<RunDetail, "recommendations"> = { recommendations: [rec("a", 1), rec("b", 2)] };
    expect(pickQuotedProduct(run, "b")).toEqual({ id: "b", sku: "SKU-b", name: "Product b" });
    expect(pickQuotedProduct(run, null)?.id).toBe("a");
    expect(pickQuotedProduct(run, "unknown")?.id).toBe("a");
    expect(pickQuotedProduct({ recommendations: [] }, null)).toBeNull();
  });
});
