/**
 * Quotation form state, validation and payload mapping. Pure functions, unit-tested.
 *
 * The form only holds what a salesperson chooses — products, quantities, discounts,
 * validity and notes. Prices, tax and totals are never computed here: they come from
 * the server's preview and are recalculated again when the quotation is saved.
 */
import type { LineInput, QuotationItem } from "./api";

export const MAX_LINES = 50;
export const MAX_NOTES = 2000;

export interface LineDraft {
  /** Stable React key; not sent to the server. */
  key: string;
  productId: string;
  sku: string;
  name: string;
  quantity: string;
  discountPercent: string;
}

export interface QuotationFormValues {
  customerId: string | null;
  validUntil: string;
  notes: string;
  lines: LineDraft[];
}

export interface LineErrors {
  quantity?: string;
  discountPercent?: string;
}

export interface QuotationFormErrors {
  customer?: string;
  validUntil?: string;
  notes?: string;
  lines?: string;
  lineErrors: Record<string, LineErrors>;
}

const QUANTITY = /^\d{1,7}(?:\.\d{1,3})?$/;
const DISCOUNT = /^\d{1,3}(?:\.\d{1,2})?$/;
const DATE = /^\d{4}-\d{2}-\d{2}$/;

export function quantityError(value: string): string | undefined {
  const v = value.trim();
  if (v === "") return "Enter a quantity.";
  if (!QUANTITY.test(v)) return "Use a number with up to 3 decimals, e.g. 2 or 1.5.";
  const n = Number(v);
  if (n <= 0) return "The quantity must be more than 0.";
  if (n > 10_000) return "The quantity cannot be more than 10,000.";
  return undefined;
}

export function discountError(value: string): string | undefined {
  const v = value.trim();
  if (v === "") return undefined; // blank means no discount
  if (!DISCOUNT.test(v)) return "Use a percentage with up to 2 decimals, e.g. 5 or 7.5.";
  if (Number(v) > 100) return "The discount cannot be more than 100%.";
  return undefined;
}

/** `today` is the IST calendar day as YYYY-MM-DD. */
export function validateQuotationForm(
  values: QuotationFormValues,
  today: string,
): QuotationFormErrors {
  const errors: QuotationFormErrors = { lineErrors: {} };
  if (!values.customerId) errors.customer = "Choose the customer this quotation is for.";
  if (values.validUntil) {
    if (!DATE.test(values.validUntil)) errors.validUntil = "Enter a valid date.";
    else if (values.validUntil < today)
      errors.validUntil = "The validity date cannot be in the past.";
  }
  if (values.notes.length > MAX_NOTES) errors.notes = `Keep notes under ${MAX_NOTES} characters.`;
  if (values.lines.length === 0) errors.lines = "Add at least one product.";
  else if (values.lines.length > MAX_LINES)
    errors.lines = `A quotation can have at most ${MAX_LINES} lines.`;
  for (const line of values.lines) {
    const lineErrors: LineErrors = {};
    const q = quantityError(line.quantity);
    const d = discountError(line.discountPercent);
    if (q) lineErrors.quantity = q;
    if (d) lineErrors.discountPercent = d;
    if (q || d) errors.lineErrors[line.key] = lineErrors;
  }
  return errors;
}

export function hasErrors(errors: QuotationFormErrors): boolean {
  return (
    Boolean(errors.customer || errors.validUntil || errors.notes || errors.lines) ||
    Object.keys(errors.lineErrors).length > 0
  );
}

export function toLineInputs(lines: readonly LineDraft[]): LineInput[] {
  return lines.map((line) => ({
    product_id: line.productId,
    quantity: line.quantity.trim(),
    discount_percent: line.discountPercent.trim() || "0",
  }));
}

/** Lines ready for a server preview, or null while any line is incomplete or invalid. */
export function previewableLines(lines: readonly LineDraft[]): LineInput[] | null {
  if (lines.length === 0 || lines.length > MAX_LINES) return null;
  const valid = lines.every(
    (line) => !quantityError(line.quantity) && !discountError(line.discountPercent),
  );
  return valid ? toLineInputs(lines) : null;
}

/** "2.000" → "2", "7.50" → "7.5", "10" → "10". */
export function trimDecimal(value: string): string {
  if (!value.includes(".")) return value;
  const trimmed = value.replace(/0+$/, "").replace(/\.$/, "");
  return trimmed === "" ? "0" : trimmed;
}

/** Lines of a saved quotation, keyed by line number (new lines use other keys). */
export function linesFromItems(items: readonly QuotationItem[]): LineDraft[] {
  return items.map((item) => ({
    key: `saved-${item.line_no}`,
    productId: item.product_id,
    sku: item.sku_snapshot,
    name: item.description_snapshot,
    quantity: trimDecimal(item.quantity),
    discountPercent:
      trimDecimal(item.discount_percent) === "0" ? "" : trimDecimal(item.discount_percent),
  }));
}

/** Add a product; if it is already on the quotation, raise that line's quantity by one. */
export function addProduct(
  lines: readonly LineDraft[],
  product: { id: string; sku: string; name: string },
  makeKey: () => string,
): LineDraft[] {
  const existing = lines.find((line) => line.productId === product.id);
  if (existing && /^\d+$/.test(existing.quantity.trim())) {
    return lines.map((line) =>
      line.key === existing.key
        ? { ...line, quantity: String(Number.parseInt(line.quantity, 10) + 1) }
        : line,
    );
  }
  return [
    ...lines,
    {
      key: makeKey(),
      productId: product.id,
      sku: product.sku,
      name: product.name,
      quantity: "1",
      discountPercent: "",
    },
  ];
}
