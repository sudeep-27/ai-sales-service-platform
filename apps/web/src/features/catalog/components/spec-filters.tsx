"use client";

import { Input, Label, Select } from "@/components/ui/input";
import type { SpecField } from "@/lib/api/types";

interface SpecFiltersProps {
  schema: SpecField[];
  values: Record<string, string>;
  onChange: (key: string, value: string) => void;
}

/** Filters for the attributes a category marks as filterable. */
export function SpecFilters({ schema, values, onChange }: SpecFiltersProps) {
  const fields = schema.filter((f) => f.filterable);
  if (fields.length === 0) return null;
  return (
    <fieldset className="grid gap-3 rounded-lg border bg-card p-3 sm:grid-cols-2 lg:grid-cols-4">
      <legend className="px-1 text-xs font-medium text-muted-foreground">Specifications</legend>
      {fields.map((field) => {
        const unit = field.unit ? ` (${field.unit})` : "";
        if (field.type === "number") {
          const minKey = `spec.${field.key}.min`;
          const maxKey = `spec.${field.key}.max`;
          return (
            <div key={field.key} className="space-y-1">
              <p className="text-sm font-medium">
                {field.label}
                {unit}
              </p>
              <div className="flex items-center gap-2">
                <Input
                  aria-label={`${field.label} minimum`}
                  inputMode="decimal"
                  placeholder="Min"
                  value={values[minKey] ?? ""}
                  onChange={(event) => onChange(minKey, event.target.value)}
                />
                <span aria-hidden className="text-muted-foreground">
                  –
                </span>
                <Input
                  aria-label={`${field.label} maximum`}
                  inputMode="decimal"
                  placeholder="Max"
                  value={values[maxKey] ?? ""}
                  onChange={(event) => onChange(maxKey, event.target.value)}
                />
              </div>
            </div>
          );
        }
        const key = `spec.${field.key}`;
        const id = `filter-${field.key}`;
        return (
          <div key={field.key} className="space-y-1">
            <Label htmlFor={id}>{field.label}</Label>
            {field.type === "select" || field.type === "boolean" ? (
              <Select
                id={id}
                value={values[key] ?? ""}
                onChange={(event) => onChange(key, event.target.value)}
              >
                <option value="">Any</option>
                {field.type === "boolean" ? (
                  <>
                    <option value="true">Yes</option>
                    <option value="false">No</option>
                  </>
                ) : (
                  (field.options ?? []).map((option) => (
                    <option key={option} value={option}>
                      {option}
                    </option>
                  ))
                )}
              </Select>
            ) : (
              <Input
                id={id}
                value={values[key] ?? ""}
                onChange={(event) => onChange(key, event.target.value)}
              />
            )}
          </div>
        );
      })}
    </fieldset>
  );
}
