/** Category attribute (specification schema) editing: draft rows ↔ API shape. */
import type { SpecField, SpecType } from "@/lib/api/types";

export interface SpecDraft {
  key: string;
  label: string;
  type: SpecType;
  unit: string;
  /** Comma-separated options for "select" attributes. */
  options: string;
  required: boolean;
  filterable: boolean;
}

const KEY = /^[a-z][a-z0-9_]{0,39}$/;

export function toDraft(field: SpecField): SpecDraft {
  return {
    key: field.key,
    label: field.label,
    type: field.type,
    unit: field.unit ?? "",
    options: (field.options ?? []).join(", "),
    required: field.required,
    filterable: field.filterable,
  };
}

export function keyFromLabel(label: string): string {
  const key = label
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .slice(0, 40);
  return /^[a-z]/.test(key) ? key : key ? `a_${key}`.slice(0, 40) : "";
}

export function parseOptions(text: string): string[] {
  return text
    .split(",")
    .map((o) => o.trim())
    .filter(Boolean);
}

export function validateSchema(drafts: SpecDraft[]): Record<string, string> {
  const errors: Record<string, string> = {};
  const seen = new Set<string>();
  drafts.forEach((d, i) => {
    if (!d.label.trim()) errors[`${i}.label`] = "Enter a label.";
    if (!KEY.test(d.key))
      errors[`${i}.key`] = "Lowercase letters, digits and _; start with a letter.";
    else if (seen.has(d.key)) errors[`${i}.key`] = "Each key must be unique.";
    seen.add(d.key);
    if (d.type === "select") {
      const options = parseOptions(d.options);
      if (options.length === 0)
        errors[`${i}.options`] = "List at least one option, separated by commas.";
      else if (new Set(options).size !== options.length)
        errors[`${i}.options`] = "Options must be unique.";
    }
    // A unit typed before switching away from "number" is hidden and dropped by toSchema().
  });
  if (drafts.length > 30) errors.schema = "Use at most 30 attributes.";
  return errors;
}

export function toSchema(drafts: SpecDraft[]): SpecField[] {
  return drafts.map((d) => ({
    key: d.key,
    label: d.label.trim(),
    type: d.type,
    unit: d.type === "number" && d.unit.trim() ? d.unit.trim() : null,
    options: d.type === "select" ? parseOptions(d.options) : null,
    required: d.required,
    filterable: d.filterable,
  }));
}
