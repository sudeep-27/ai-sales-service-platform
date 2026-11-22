/**
 * Questionnaire form state, validation and payload mapping, plus display helpers for runs.
 * Pure functions, unit-tested. The server validates every answer again; these checks only
 * give quick feedback. Scores are never computed here.
 */
import { formatMoney } from "@/lib/format";

import type {
  Availability,
  CategorySettings,
  Factor,
  Question,
  Questionnaire,
  RecommendationCategory,
  RecommendedProduct,
  RecommenderSettings,
  RecommenderSettingsUpdate,
  RunDetail,
} from "./api";

export type AnswerValue = string | boolean;
export type Answers = Record<string, AnswerValue>;
export type AnswerErrors = Record<string, string>;

const MONEY = /^\d{1,10}(\.\d{1,2})?$/;

export function initialAnswers(questionnaire: Questionnaire): Answers {
  const answers: Answers = {};
  for (const q of questionnaire.questions) {
    if (q.type === "boolean") answers[q.key] = q.default === true;
    else answers[q.key] = q.default === null || q.default === undefined ? "" : String(q.default);
  }
  return answers;
}

function isEmpty(value: AnswerValue | undefined): boolean {
  return value === undefined || (typeof value === "string" && value.trim() === "");
}

/** Strip spaces and Indian digit grouping: "1,85,000" → "185000". */
export function cleanNumber(value: string): string {
  return value.replace(/[\s,]/g, "");
}

function rangeError(q: Question, n: number): string | undefined {
  const unit = q.unit && q.type !== "money" ? ` ${q.unit}` : "";
  const prefix = q.type === "money" ? "₹" : "";
  if (q.minimum !== null && n < q.minimum) return `Enter at least ${prefix}${q.minimum}${unit}.`;
  if (q.maximum !== null && n > q.maximum) return `Enter at most ${prefix}${q.maximum}${unit}.`;
  return undefined;
}

function questionError(q: Question, value: AnswerValue | undefined): string | undefined {
  if (q.type === "boolean") return undefined;
  if (isEmpty(value)) return q.required ? `${q.label} is required.` : undefined;
  const text = String(value).trim();
  if (q.type === "select") {
    return q.options.some((o) => o.value === text) ? undefined : "Choose one of the options.";
  }
  if (q.type === "text") return text.length > 60 ? "Keep it under 60 characters." : undefined;
  const raw = cleanNumber(text);
  if (q.type === "money") {
    if (!MONEY.test(raw)) return "Enter an amount in rupees, like 150000.";
    return rangeError(q, Number(raw));
  }
  if (q.type === "integer" && !/^\d+$/.test(raw)) return "Enter a whole number.";
  const n = Number(raw);
  if (!Number.isFinite(n)) return "Enter a number.";
  return rangeError(q, n);
}

export function validateAnswers(questionnaire: Questionnaire, answers: Answers): AnswerErrors {
  const errors: AnswerErrors = {};
  for (const q of questionnaire.questions) {
    const error = questionError(q, answers[q.key]);
    if (error) errors[q.key] = error;
  }
  for (const group of questionnaire.one_of) {
    if (group.every((key) => isEmpty(answers[key]))) {
      const labels = group.map(
        (key) => questionnaire.questions.find((q) => q.key === key)?.label ?? key,
      );
      const first = group[0];
      if (first && !errors[first])
        errors[first] = `Answer one of: ${labels.join(" / ").toLowerCase()}.`;
    }
  }
  return errors;
}

/** The request body: empty answers left out, numbers as numbers, money as strings. */
export function toRunInputs(
  questionnaire: Questionnaire,
  answers: Answers,
): Record<string, string | number | boolean> {
  const inputs: Record<string, string | number | boolean> = {};
  for (const q of questionnaire.questions) {
    const value = answers[q.key];
    if (q.type === "boolean") {
      inputs[q.key] = value === true;
      continue;
    }
    if (isEmpty(value)) continue;
    const text = String(value).trim();
    if (q.type === "number") inputs[q.key] = Number(cleanNumber(text));
    else if (q.type === "integer") inputs[q.key] = Number.parseInt(cleanNumber(text), 10);
    else if (q.type === "money") inputs[q.key] = cleanNumber(text);
    else inputs[q.key] = text;
  }
  return inputs;
}

/** Field errors from the server (`inputs.monthly_units_kwh`) mapped to question keys. */
export function serverFieldErrors(
  errors: readonly { field: string; message: string }[],
): AnswerErrors {
  const out: AnswerErrors = {};
  for (const e of errors) {
    const key = e.field.startsWith("inputs.") ? e.field.slice("inputs.".length) : e.field;
    if (!out[key]) out[key] = e.message;
  }
  return out;
}

// ------------------------------------------------------------------ display

export function scorePercent(score: number): number {
  return Math.round(Math.min(Math.max(score, 0), 1) * 100);
}

export function weightPercent(weight: number): number {
  return Math.round(weight * 100);
}

/** A factor's share of the total score, in points out of 100. */
export function factorPoints(factor: Factor): string {
  return (factor.contribution * 100).toFixed(1).replace(/\.0$/, "");
}

/** The customer's answers in words, in questionnaire order. */
export function answerSummary(
  questionnaire: Questionnaire | undefined,
  inputs: Record<string, unknown>,
): { label: string; value: string }[] {
  if (!questionnaire) return [];
  const out: { label: string; value: string }[] = [];
  for (const q of questionnaire.questions) {
    const value = inputs[q.key];
    if (value === undefined || value === null || value === "") continue;
    let text: string;
    if (q.type === "boolean") text = value === true ? "Yes" : "No";
    else if (q.type === "select")
      text = q.options.find((o) => o.value === value)?.label ?? String(value);
    else if (q.type === "money") text = formatMoney(String(value));
    else text = q.unit ? `${String(value)} ${q.unit}` : String(value);
    out.push({ label: q.label, value: text });
  }
  return out;
}

/** Where "Start quotation" goes: the quotation form prefilled from this run. */
export function quotationHref(run: Pick<RunDetail, "id">, productId?: string): string {
  const params = new URLSearchParams({ recommendation: run.id });
  if (productId) params.set("product", productId);
  return `/app/quotations/new?${params.toString()}`;
}

/** Where to start a recommendation for a lead or a customer (staff). */
export function recommendHref(
  context: { leadId?: string | null; customerId?: string | null } = {},
): string {
  const params = new URLSearchParams();
  if (context.leadId) params.set("lead", context.leadId);
  else if (context.customerId) params.set("customer", context.customerId);
  const query = params.toString();
  return query ? `/app/recommend?${query}` : "/app/recommend";
}

/** The product a quotation started from a run should begin with: the chosen one, else the
 * best match; none when nothing fitted. */
export function pickQuotedProduct(
  run: Pick<RunDetail, "recommendations">,
  productId: string | null,
): { id: string; sku: string; name: string } | null {
  const chosen =
    run.recommendations.find((r) => r.product_id === productId) ?? run.recommendations[0];
  return chosen ? { id: chosen.product_id, sku: chosen.sku, name: chosen.name } : null;
}

// ------------------------------------------------------------------ guided form

export interface Step {
  title: string;
  questions: Question[];
}

/** The questionnaire's steps, in the order the server lists the questions. */
export function formSteps(questionnaire: Questionnaire): Step[] {
  const steps: Step[] = [];
  for (const q of questionnaire.questions) {
    const title = q.section || "Questions";
    const step = steps.find((s) => s.title === title);
    if (step) step.questions.push(q);
    else steps.push({ title, questions: [q] });
  }
  return steps;
}

/** Errors for the questions on one step only (checked before moving on). */
export function stepErrors(
  questionnaire: Questionnaire,
  answers: Answers,
  step: Step,
): AnswerErrors {
  const keys = new Set(step.questions.map((q) => q.key));
  const all = validateAnswers(questionnaire, answers);
  return Object.fromEntries(Object.entries(all).filter(([key]) => keys.has(key)));
}

/** The first step with an error (for jumping back after the server refuses an answer). */
export function firstStepWithError(steps: Step[], errors: AnswerErrors): number {
  const index = steps.findIndex((s) => s.questions.some((q) => errors[q.key]));
  return index === -1 ? 0 : index;
}

// ------------------------------------------------------------------ availability and comparison

export function availabilityText(availability: Availability | null, units: number | null): string {
  if (availability === "in_stock") return units && units > 0 ? `In stock (${units})` : "In stock";
  if (availability === "made_to_order") return "Made to order";
  if (availability === "out_of_stock") return "Out of stock";
  return "Not recorded";
}

export const MAX_COMPARE = 3;

/** Add or remove a product from the comparison (at most three; the oldest choice drops). */
export function toggleCompare(selected: readonly string[], productId: string): string[] {
  if (selected.includes(productId)) return selected.filter((id) => id !== productId);
  const next = [...selected, productId];
  return next.length > MAX_COMPARE ? next.slice(next.length - MAX_COMPARE) : next;
}

export interface ComparisonRow {
  key: string;
  label: string;
  values: string[];
  /** The products differ on this row (highlighted in the table). */
  differs: boolean;
}

function row(key: string, label: string, values: string[]): ComparisonRow {
  return { key, label, values, differs: new Set(values).size > 1 };
}

/** Side-by-side rows: price, availability, the product attributes, then each factor's
 * points. Everything comes from the server; nothing is re-scored here. */
export function comparisonRows(
  products: readonly RecommendedProduct[],
  formatMoney: (amount: string) => string,
): ComparisonRow[] {
  if (products.length === 0) return [];
  const rows: ComparisonRow[] = [
    row(
      "score",
      "Match score",
      products.map((p) => `${scorePercent(p.total_score)}/100`),
    ),
    row(
      "installed_price",
      "Installed price",
      products.map((p) => formatMoney(p.installed_price)),
    ),
    row(
      "installation",
      "of which installation",
      products.map((p) =>
        Number(p.installation_charge) > 0 ? formatMoney(p.installation_charge) : "Included / none",
      ),
    ),
    row(
      "availability",
      "Availability",
      products.map((p) => availabilityText(p.availability, p.available_units)),
    ),
  ];
  const attributeKeys: { key: string; label: string }[] = [];
  for (const p of products) {
    for (const a of p.attributes) {
      if (!attributeKeys.some((k) => k.key === a.key))
        attributeKeys.push({ key: a.key, label: a.label });
    }
  }
  for (const { key, label } of attributeKeys) {
    rows.push(
      row(
        `attr:${key}`,
        label,
        products.map((p) => p.attributes.find((a) => a.key === key)?.value ?? "Not listed"),
      ),
    );
  }
  const factorKeys =
    products[0]?.factors.map((f) => ({ key: f.key, label: f.label, weight: f.weight })) ?? [];
  for (const f of factorKeys) {
    rows.push(
      row(
        `factor:${f.key}`,
        `${f.label} (up to ${weightPercent(f.weight)})`,
        products.map((p) => {
          const factor = p.factors.find((x) => x.key === f.key);
          return factor ? factorPoints(factor) : "-";
        }),
      ),
    );
  }
  return rows;
}

// ------------------------------------------------------------------ scoring settings

/** Weights as percentage strings per category, for the settings form. */
export type WeightInputs = Record<string, Record<string, string>>;

function percentText(weight: number): string {
  return String(Math.round(weight * 1000) / 10);
}

export function toWeightInputs(settings: RecommenderSettings): WeightInputs {
  const out: WeightInputs = {};
  for (const c of settings.categories) {
    out[c.category] = Object.fromEntries(c.factors.map((f) => [f.key, percentText(f.weight)]));
  }
  return out;
}

export function defaultWeightInputs(category: CategorySettings): Record<string, string> {
  return Object.fromEntries(category.factors.map((f) => [f.key, percentText(f.default_weight)]));
}

export function weightsTotal(values: Record<string, string>): number {
  return Math.round(Object.values(values).reduce((sum, v) => sum + (Number(v) || 0), 0) * 10) / 10;
}

const PERCENT = /^\d{1,3}(\.\d)?$/;

/** Per category: the reason the weights cannot be saved, if any. The server checks again. */
export function weightInputErrors(inputs: WeightInputs): Record<string, string> {
  const errors: Record<string, string> = {};
  for (const [category, values] of Object.entries(inputs)) {
    const bad = Object.values(values).some((v) => !PERCENT.test(v.trim()) || Number(v) > 100);
    if (bad) {
      errors[category] = "Each weight is a number from 0 to 100 (one decimal at most).";
      continue;
    }
    const total = weightsTotal(values);
    if (total !== 100)
      errors[category] = `The weights add up to ${total}%; they must add up to 100%.`;
  }
  return errors;
}

export function toSettingsUpdate(
  inputs: WeightInputs,
  excludeOutOfStock: boolean,
): RecommenderSettingsUpdate {
  const weights: RecommenderSettingsUpdate["weights"] = {};
  for (const [category, values] of Object.entries(inputs)) {
    weights[category as RecommendationCategory] = Object.fromEntries(
      Object.entries(values).map(([key, v]) => [key, Math.round(Number(v) * 10) / 1000]),
    );
  }
  return { weights, exclude_out_of_stock: excludeOutOfStock };
}
