/**
 * Product form state, client-side validation and conversion to API payloads.
 * Pure functions (tested); the API validates everything again.
 */
import type { ProductDetail, SpecField, SpecValue, UnitOfMeasure } from "@/lib/api/types";

export interface ImageDraft {
  url: string;
  altText: string;
}

export interface ProductFormValues {
  categoryId: string;
  sku: string;
  name: string;
  slug: string;
  brand: string;
  model: string;
  description: string;
  unitOfMeasure: UnitOfMeasure;
  price: string;
  taxRate: string;
  warrantyMonths: string;
  installationRequired: boolean;
  installationCharge: string;
  installationNotes: string;
  lowStockThreshold: string;
  /** Whole months between routine maintenance visits; "" = none. */
  maintenanceMonths: string;
  maintenanceTask: string;
  isStocked: boolean;
  isPublished: boolean;
  /** Raw input per attribute key: text for number/text/select, "true"/"false"/"" for yes/no. */
  specs: Record<string, string>;
  images: ImageDraft[];
}

export type FormErrors = Record<string, string>;

export const MAX_IMAGES = 8;
const MONEY = /^\d{1,10}(?:\.\d{1,2})?$/;
const TAX = /^\d{1,3}(?:\.\d{1,2})?$/;
const SKU = /^[A-Z0-9][A-Z0-9-]{1,39}$/;
const SLUG = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
const WHOLE = /^\d{1,6}$/;
const NUMBER = /^-?\d+(?:\.\d+)?$/;
const HTTPS_URL = /^https:\/\/\S+$/;

export const EMPTY_PRODUCT_FORM: ProductFormValues = {
  categoryId: "",
  sku: "",
  name: "",
  slug: "",
  brand: "",
  model: "",
  description: "",
  unitOfMeasure: "unit",
  price: "",
  taxRate: "18.00",
  warrantyMonths: "12",
  installationRequired: false,
  installationCharge: "0.00",
  installationNotes: "",
  lowStockThreshold: "0",
  maintenanceMonths: "",
  maintenanceTask: "",
  isStocked: true,
  isPublished: false,
  specs: {},
  images: [],
};

export function slugify(text: string): string {
  return text
    .toLowerCase()
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 80)
    .replace(/-+$/g, "");
}

function specToInput(value: SpecValue | undefined): string {
  if (value === undefined) return "";
  return String(value);
}

export function fromProduct(product: ProductDetail): ProductFormValues {
  return {
    categoryId: product.category_id,
    sku: product.sku,
    name: product.name,
    slug: product.slug,
    brand: product.brand ?? "",
    model: product.model ?? "",
    description: product.description ?? "",
    unitOfMeasure: product.unit_of_measure,
    price: product.current_price,
    taxRate: product.tax_rate,
    warrantyMonths: String(product.warranty_months),
    installationRequired: product.installation_required,
    installationCharge: product.installation_charge,
    installationNotes: product.installation_notes ?? "",
    lowStockThreshold: String(product.low_stock_threshold),
    maintenanceMonths:
      product.maintenance_interval_months === null
        ? ""
        : String(product.maintenance_interval_months),
    maintenanceTask: product.maintenance_task ?? "",
    isStocked: product.is_stocked,
    isPublished: product.is_published,
    specs: Object.fromEntries(
      Object.entries(product.specifications).map(([key, value]) => [key, specToInput(value)]),
    ),
    images: product.images.map((image) => ({ url: image.url, altText: image.alt_text })),
  };
}

/** Convert raw inputs to typed specification values; blank optional values are left out. */
export function specValues(
  schema: SpecField[],
  raw: Record<string, string>,
): Record<string, SpecValue> {
  const out: Record<string, SpecValue> = {};
  for (const field of schema) {
    const value = (raw[field.key] ?? "").trim();
    if (value === "") continue;
    if (field.type === "number") {
      if (NUMBER.test(value)) out[field.key] = Number(value);
    } else if (field.type === "boolean") {
      if (value === "true" || value === "false") out[field.key] = value === "true";
    } else {
      out[field.key] = value;
    }
  }
  return out;
}

export function validateProductForm(
  values: ProductFormValues,
  schema: SpecField[],
  mode: "create" | "edit",
): FormErrors {
  const errors: FormErrors = {};
  if (!values.categoryId) errors.category_id = "Choose a category.";
  if (mode === "create" && !SKU.test(values.sku)) {
    errors.sku = "Use 2–40 capital letters, digits or hyphens, e.g. SOL-KIT-3KW.";
  }
  if (values.name.trim().length < 2) errors.name = "Enter a product name (at least 2 characters).";
  if (!SLUG.test(values.slug)) errors.slug = "Use lowercase letters, digits and single hyphens.";
  if (mode === "create") {
    if (!MONEY.test(values.price))
      errors.current_price = "Enter a price in rupees, e.g. 14500 or 14500.50.";
    if (!TAX.test(values.taxRate) || Number(values.taxRate) > 100) {
      errors.tax_rate = "Enter a tax rate between 0 and 100.";
    }
  }
  if (!WHOLE.test(values.warrantyMonths) || Number(values.warrantyMonths) > 600) {
    errors.warranty_months = "Enter whole months between 0 and 600.";
  }
  if (!MONEY.test(values.installationCharge))
    errors.installation_charge = "Enter an amount, e.g. 2500.";
  if (!WHOLE.test(values.lowStockThreshold) || Number(values.lowStockThreshold) > 100_000) {
    errors.low_stock_threshold = "Enter a whole number (0 turns alerts off).";
  }
  const months = values.maintenanceMonths.trim();
  const task = values.maintenanceTask.trim();
  if (months && (!WHOLE.test(months) || Number(months) < 1 || Number(months) > 120)) {
    errors.maintenance_interval_months = "Enter whole months between 1 and 120.";
  } else if (months && !task) {
    errors.maintenance_task = "Say what the maintenance visit does.";
  } else if (!months && task) {
    errors.maintenance_interval_months = "Say how often, or clear the task.";
  }
  if (task && (task.length < 3 || task.length > 120))
    errors.maintenance_task = "Use 3 to 120 characters.";
  if (values.description.length > 5000)
    errors.description = "Keep the description under 5,000 characters.";
  if (values.installationNotes.length > 2000)
    errors.installation_notes = "Keep notes under 2,000 characters.";

  for (const field of schema) {
    const raw = (values.specs[field.key] ?? "").trim();
    const key = `specifications.${field.key}`;
    if (raw === "") {
      if (field.required) errors[key] = `${field.label} is required.`;
      continue;
    }
    if (field.type === "number" && !NUMBER.test(raw))
      errors[key] = `${field.label} must be a number.`;
    if (field.type === "select" && !(field.options ?? []).includes(raw)) {
      errors[key] = `Choose one of the listed options.`;
    }
    if (field.type === "text" && raw.length > 200)
      errors[key] = `${field.label} must be at most 200 characters.`;
  }

  if (values.images.length > MAX_IMAGES) errors.images = `Add at most ${MAX_IMAGES} images.`;
  values.images.forEach((image, index) => {
    if (!HTTPS_URL.test(image.url.trim()))
      errors[`images.${index}.url`] = "Use a secure https:// link.";
    if (!image.altText.trim())
      errors[`images.${index}.alt_text`] = "Describe the image for screen readers.";
  });
  return errors;
}

function common(values: ProductFormValues, schema: SpecField[]): Record<string, unknown> {
  const optional = (text: string) => (text.trim() ? text.trim() : null);
  return {
    category_id: values.categoryId,
    name: values.name.trim(),
    slug: values.slug,
    brand: optional(values.brand),
    model: optional(values.model),
    description: optional(values.description),
    specifications: specValues(schema, values.specs),
    unit_of_measure: values.unitOfMeasure,
    warranty_months: Number(values.warrantyMonths),
    installation_required: values.installationRequired,
    installation_charge: values.installationCharge,
    installation_notes: optional(values.installationNotes),
    low_stock_threshold: Number(values.lowStockThreshold),
    maintenance_interval_months: values.maintenanceMonths.trim()
      ? Number(values.maintenanceMonths.trim())
      : null,
    maintenance_task: optional(values.maintenanceTask),
    is_stocked: values.isStocked,
    is_published: values.isPublished,
    images: values.images.map((image) => ({
      url: image.url.trim(),
      alt_text: image.altText.trim(),
    })),
  };
}

export function toCreatePayload(
  values: ProductFormValues,
  schema: SpecField[],
): Record<string, unknown> {
  return {
    ...common(values, schema),
    sku: values.sku,
    current_price: values.price,
    tax_rate: values.taxRate,
  };
}

/**
 * Only send what changed, plus the version for optimistic locking. Price and tax are
 * changed separately so every change lands in the price history.
 */
export function toUpdatePayload(
  values: ProductFormValues,
  schema: SpecField[],
  original: ProductFormValues,
  version: number,
): Record<string, unknown> {
  const next = common(values, schema);
  const before = common(original, schema);
  const payload: Record<string, unknown> = { version };
  for (const [key, value] of Object.entries(next)) {
    if (JSON.stringify(value) !== JSON.stringify(before[key])) payload[key] = value;
  }
  // A category change must re-send the specifications for the new category.
  if ("category_id" in payload) payload.specifications = next.specifications;
  return payload;
}

/** API field paths look like `images[0].url`; the form uses `images.0.url`. */
export function normaliseFieldPath(path: string): string {
  return path.replace(/\[(\d+)\]/g, ".$1");
}
