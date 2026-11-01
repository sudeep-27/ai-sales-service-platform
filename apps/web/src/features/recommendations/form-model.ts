/**
 * Questionnaire form state, validation and payload mapping, plus display helpers for runs.
 * Pure functions, unit-tested. The server validates every answer again; these checks only
 * give quick feedback. Scores are never computed here.
 */
import type { Factor, Question, Questionnaire, RunDetail } from "./api";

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
      const labels = group.map((key) => questionnaire.questions.find((q) => q.key === key)?.label ?? key);
      const first = group[0];
      if (first && !errors[first]) errors[first] = `Answer one of: ${labels.join(" / ").toLowerCase()}.`;
    }
  }
  return errors;
}

/** The request body: empty answers left out, numbers as numbers, money as strings. */
export function toRunInputs(questionnaire: Questionnaire, answers: Answers): Record<string, string | number | boolean> {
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
export function serverFieldErrors(errors: readonly { field: string; message: string }[]): AnswerErrors {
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
    else if (q.type === "select") text = q.options.find((o) => o.value === value)?.label ?? String(value);
    else if (q.type === "money") text = `₹${Number(value).toLocaleString("en-IN")}`;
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
export function recommendHref(context: { leadId?: string | null; customerId?: string | null } = {}): string {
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
  const chosen = run.recommendations.find((r) => r.product_id === productId) ?? run.recommendations[0];
  return chosen ? { id: chosen.product_id, sku: chosen.sku, name: chosen.name } : null;
}
