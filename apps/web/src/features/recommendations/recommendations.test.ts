import { describe, expect, it } from "vitest";

import {
  runListParams,
  type Questionnaire,
  type RecommendedProduct,
  type RecommenderSettings,
  type RunDetail,
} from "./api";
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
  availabilityText,
  comparisonRows,
  defaultWeightInputs,
  firstStepWithError,
  formSteps,
  stepErrors,
  toSettingsUpdate,
  toWeightInputs,
  toggleCompare,
  weightInputErrors,
  weightsTotal,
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
      section: "Your electricity",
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
      section: "Your electricity",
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
      section: "Your electricity",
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
      section: "System",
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
      section: "System",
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
      section: "System",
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
    expect(errors.monthly_units_kwh).toContain(
      "monthly electricity use / or: average monthly bill",
    );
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
    expect(
      toRunInputs(solar, { ...initialAnswers(solar), monthly_bill_inr: "1,85,000" })
        .monthly_bill_inr,
    ).toBe("185000");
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
    const factor = {
      key: "capacity",
      label: "Size fit",
      weight: 0.35,
      raw: "3 kW",
      normalised: 1,
      contribution: 0.35,
      sentence: "",
    };
    expect(factorPoints(factor)).toBe("35");
    expect(factorPoints({ ...factor, contribution: 0.304 })).toBe("30.4");
  });

  it("summarises the answers in words", () => {
    expect(
      answerSummary(solar, {
        monthly_units_kwh: 300,
        supply_phase: "three",
        monthly_bill_inr: "185000",
        outdoor: false,
      }),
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
    expect(quotationHref({ id: "r1" }, "p2")).toBe(
      "/app/quotations/new?recommendation=r1&product=p2",
    );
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
      installation_charge: "0.00",
      installed_price: "1000.00",
      availability: "in_stock" as const,
      available_units: 2,
      headline: "",
      factors: [],
      warnings: [],
      attributes: [],
    });
    const run: Pick<RunDetail, "recommendations"> = { recommendations: [rec("a", 1), rec("b", 2)] };
    expect(pickQuotedProduct(run, "b")).toEqual({ id: "b", sku: "SKU-b", name: "Product b" });
    expect(pickQuotedProduct(run, null)?.id).toBe("a");
    expect(pickQuotedProduct(run, "unknown")?.id).toBe("a");
    expect(pickQuotedProduct({ recommendations: [] }, null)).toBeNull();
  });
});

describe("the guided form", () => {
  it("groups questions into steps in the server's order", () => {
    const steps = formSteps(solar);
    expect(steps.map((s) => [s.title, s.questions.map((q) => q.key)])).toEqual([
      ["Your electricity", ["monthly_units_kwh", "monthly_bill_inr", "supply_phase"]],
      ["System", ["backup_hours", "entry_points", "outdoor"]],
    ]);
  });

  it("checks one step at a time and finds the step with a problem", () => {
    const steps = formSteps(solar);
    const [electricity, system] = steps;
    if (!electricity || !system) throw new Error("steps missing");
    const answers = { ...initialAnswers(solar), backup_hours: "99" };
    expect(Object.keys(stepErrors(solar, answers, electricity))).toEqual(["monthly_units_kwh"]);
    expect(Object.keys(stepErrors(solar, answers, system))).toEqual(["backup_hours"]);
    expect(firstStepWithError(steps, { backup_hours: "bad" })).toBe(1);
    expect(firstStepWithError(steps, {})).toBe(0);
  });
});

describe("comparing products", () => {
  const product = (
    id: string,
    overrides: Partial<RecommendedProduct> = {},
  ): RecommendedProduct => ({
    product_id: id,
    sku: `SKU-${id}`,
    name: `Kit ${id}`,
    rank: 1,
    total_score: 0.9,
    price: "185000.00",
    installation_charge: "8000.00",
    installed_price: "193000.00",
    availability: "in_stock",
    available_units: 3,
    headline: "",
    factors: [
      {
        key: "capacity",
        label: "Size fit",
        weight: 0.35,
        raw: "3 kW",
        normalised: 1,
        contribution: 0.35,
        sentence: "",
      },
    ],
    warnings: [],
    attributes: [
      { key: "capacity_kw", label: "Capacity", value: "3 kW" },
      { key: "warranty", label: "Warranty", value: "5-year warranty" },
    ],
    ...overrides,
  });

  it("keeps at most three, dropping the oldest choice", () => {
    expect(toggleCompare([], "a")).toEqual(["a"]);
    expect(toggleCompare(["a"], "a")).toEqual([]);
    expect(toggleCompare(["a", "b", "c"], "d")).toEqual(["b", "c", "d"]);
  });

  it("builds rows from the server's values and marks differences", () => {
    const rows = comparisonRows(
      [
        product("a"),
        product("b", {
          rank: 2,
          total_score: 0.8,
          installed_price: "247000.00",
          availability: "made_to_order",
          attributes: [{ key: "capacity_kw", label: "Capacity", value: "4 kW" }],
          factors: [
            {
              key: "capacity",
              label: "Size fit",
              weight: 0.35,
              raw: "4 kW",
              normalised: 0.8,
              contribution: 0.28,
              sentence: "",
            },
          ],
        }),
      ],
      (amount) => `₹${amount}`,
    );
    const byKey = Object.fromEntries(rows.map((r) => [r.key, r]));
    expect(byKey.score?.values).toEqual(["90/100", "80/100"]);
    expect(byKey.installed_price?.values).toEqual(["₹193000.00", "₹247000.00"]);
    expect(byKey.availability?.values).toEqual(["In stock (3)", "Made to order"]);
    expect(byKey["attr:capacity_kw"]?.differs).toBe(true);
    expect(byKey["attr:warranty"]?.values).toEqual(["5-year warranty", "Not listed"]);
    expect(byKey["factor:capacity"]?.label).toBe("Size fit (up to 35)");
    expect(byKey["factor:capacity"]?.values).toEqual(["35", "28"]);
    expect(byKey.installation?.differs).toBe(false);
  });

  it("describes availability", () => {
    expect(availabilityText("in_stock", 0)).toBe("In stock");
    expect(availabilityText("out_of_stock", null)).toBe("Out of stock");
    expect(availabilityText(null, null)).toBe("Not recorded");
  });
});

describe("scoring weights form", () => {
  const settings: RecommenderSettings = {
    categories: [
      {
        category: "purifier",
        label: "Water purifier",
        customised: false,
        factors: [
          { key: "technology", label: "Technology fit", weight: 0.35, default_weight: 0.35 },
          { key: "capacity", label: "Tank size", weight: 0.2, default_weight: 0.2 },
          { key: "budget", label: "Budget", weight: 0.2, default_weight: 0.2 },
          { key: "maintenance", label: "Running cost", weight: 0.1, default_weight: 0.1 },
          { key: "warranty", label: "Warranty", weight: 0.1, default_weight: 0.1 },
          { key: "availability", label: "Availability", weight: 0.05, default_weight: 0.05 },
        ],
      },
    ],
    exclude_out_of_stock: true,
    default_exclude_out_of_stock: true,
    ruleset_version: "rec-rules-2026.11",
  };

  it("shows weights as percentages and checks they add up to 100", () => {
    const inputs = toWeightInputs(settings);
    expect(inputs.purifier).toEqual({
      technology: "35",
      capacity: "20",
      budget: "20",
      maintenance: "10",
      warranty: "10",
      availability: "5",
    });
    expect(weightsTotal(inputs.purifier ?? {})).toBe(100);
    expect(weightInputErrors(inputs)).toEqual({});
    const off = { purifier: { ...inputs.purifier, technology: "40" } };
    expect(weightInputErrors(off).purifier).toContain("add up to 105%");
    const bad = { purifier: { ...inputs.purifier, technology: "-5" } };
    expect(weightInputErrors(bad).purifier).toContain("from 0 to 100");
  });

  it("sends fractions and can restore the defaults", () => {
    const inputs = {
      purifier: { ...toWeightInputs(settings).purifier, technology: "30", capacity: "25" },
    };
    const update = toSettingsUpdate(inputs, false);
    expect(update.exclude_out_of_stock).toBe(false);
    expect(update.weights.purifier?.technology).toBe(0.3);
    expect(update.weights.purifier?.capacity).toBe(0.25);
    const category = settings.categories[0];
    if (!category) throw new Error("category missing");
    expect(defaultWeightInputs(category).technology).toBe("35");
  });
});
