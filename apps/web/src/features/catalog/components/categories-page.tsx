"use client";

import { useState } from "react";
import { Pencil, Plus, Trash2 } from "lucide-react";

import { PageHeader } from "@/components/app/page-header";
import { AccessDenied, EmptyState, ErrorState } from "@/components/feedback/states";
import { FormField } from "@/components/forms/form-field";
import { useToast } from "@/components/feedback/toaster";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Checkbox, Input, Label, Select, Textarea } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { can } from "@/features/session/roles";
import { useSession } from "@/features/session/session-provider";
import { ApiError } from "@/lib/api/errors";
import type { Category, SpecType } from "@/lib/api/types";
import { formatNumber } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

import { createCategory, listCategories, updateCategory } from "../api";
import { slugify } from "../product-form-model";
import { keyFromLabel, toDraft, toSchema, validateSchema, type SpecDraft } from "../schema-model";

const TYPE_LABELS: Record<SpecType, string> = {
  number: "Number",
  text: "Text",
  boolean: "Yes / no",
  select: "Choice",
};

export function CategoriesPage() {
  const { user } = useSession();
  const categories = useAsync(() => listCategories(true), []);
  const [editing, setEditing] = useState<Category | "new" | null>(null);

  if (!can(user, "catalog:manage")) {
    return (
      <>
        <PageHeader
          title="Categories"
          breadcrumbs={[{ label: "Products", href: "/app/products" }, { label: "Categories" }]}
        />
        <AccessDenied description="Only catalogue managers can change categories." />
      </>
    );
  }

  return (
    <>
      <PageHeader
        title="Categories"
        description="Each category defines the specifications its products carry and which ones customers can filter by."
        breadcrumbs={[{ label: "Products", href: "/app/products" }, { label: "Categories" }]}
        actions={
          <Button onClick={() => setEditing("new")}>
            <Plus aria-hidden />
            New category
          </Button>
        }
      />
      {categories.status === "error" && !categories.data ? (
        <div className="rounded-lg border bg-card">
          <ErrorState description={categories.error?.message} onRetry={categories.reload} />
        </div>
      ) : !categories.data ? (
        <Skeleton className="h-64 w-full" />
      ) : categories.data.length === 0 ? (
        <div className="rounded-lg border bg-card">
          <EmptyState
            title="No categories yet"
            description="Create one to start adding products."
          />
        </div>
      ) : (
        <ul className="grid gap-4 md:grid-cols-2">
          {categories.data.map((category) => (
            <li key={category.id} className="space-y-3 rounded-lg border bg-card p-4">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="flex items-center gap-2 font-medium">
                    {category.name}
                    {!category.is_active ? <Badge variant="neutral">Hidden</Badge> : null}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {formatNumber(category.product_count)} active product
                    {category.product_count === 1 ? "" : "s"} ·{" "}
                    <span className="font-mono">{category.slug}</span>
                  </p>
                </div>
                <Button variant="outline" size="sm" onClick={() => setEditing(category)}>
                  <Pencil aria-hidden />
                  Edit
                </Button>
              </div>
              {category.description ? (
                <p className="text-sm text-muted-foreground">{category.description}</p>
              ) : null}
              {category.spec_schema.length > 0 ? (
                <ul className="flex flex-wrap gap-1.5" aria-label={`${category.name} attributes`}>
                  {category.spec_schema.map((field) => (
                    <li key={field.key}>
                      <Badge variant="outline">
                        {field.label}
                        {field.unit ? ` (${field.unit})` : ""}
                        {field.required ? " · required" : ""}
                        {field.filterable ? " · filter" : ""}
                      </Badge>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-xs text-muted-foreground">No attributes defined.</p>
              )}
            </li>
          ))}
        </ul>
      )}
      {editing ? (
        <CategoryDialog
          category={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            categories.reload();
          }}
        />
      ) : null}
    </>
  );
}

function CategoryDialog({
  category,
  onClose,
  onSaved,
}: {
  category: Category | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const toast = useToast();
  const [name, setName] = useState(category?.name ?? "");
  const [slug, setSlug] = useState(category?.slug ?? "");
  const [description, setDescription] = useState(category?.description ?? "");
  const [active, setActive] = useState(category?.is_active ?? true);
  const [drafts, setDrafts] = useState<SpecDraft[]>(category?.spec_schema.map(toDraft) ?? []);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const updateDraft = (index: number, patch: Partial<SpecDraft>) =>
    setDrafts((list) => list.map((d, i) => (i === index ? { ...d, ...patch } : d)));

  const save = async () => {
    const found = validateSchema(drafts);
    if (name.trim().length < 2) found.name = "Enter a name (at least 2 characters).";
    if (!category && !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(slug))
      found.slug = "Lowercase letters, digits and hyphens.";
    setErrors(found);
    setFormError(null);
    if (Object.keys(found).length > 0) return;
    setSaving(true);
    try {
      const input = {
        name: name.trim(),
        description: description.trim() || null,
        spec_schema: toSchema(drafts),
        sort_order: category?.sort_order ?? 0,
      };
      if (category) await updateCategory(category.id, { ...input, is_active: active });
      else await createCategory({ ...input, slug });
      toast.success(category ? "Category saved" : "Category created");
      onSaved();
    } catch (error) {
      setFormError(
        error instanceof ApiError
          ? (error.detail ?? error.title)
          : "The category could not be saved.",
      );
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => (open ? undefined : onClose())}
      title={category ? `Edit ${category.name}` : "New category"}
      className="max-w-3xl"
      footer={
        <>
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={save} disabled={saving}>
            {saving ? "Saving…" : "Save category"}
          </Button>
        </>
      }
    >
      <div className="max-h-[65vh] space-y-4 overflow-y-auto pr-1">
        {formError ? (
          <p role="alert" className="rounded-md bg-danger-subtle px-3 py-2 text-sm text-danger">
            {formError}
          </p>
        ) : null}
        <div className="grid gap-4 sm:grid-cols-2">
          <FormField label="Name" required error={errors.name}>
            {(control) => (
              <Input
                {...control}
                value={name}
                maxLength={80}
                onChange={(e) => {
                  setName(e.target.value);
                  if (!category) setSlug(slugify(e.target.value));
                }}
              />
            )}
          </FormField>
          <FormField
            label="Slug"
            required
            error={errors.slug}
            hint={category ? "Cannot change after creation." : undefined}
          >
            {(control) => (
              <Input
                {...control}
                value={slug}
                disabled={Boolean(category)}
                onChange={(e) => setSlug(e.target.value.toLowerCase())}
              />
            )}
          </FormField>
          <FormField label="Description" className="sm:col-span-2">
            {(control) => (
              <Textarea
                {...control}
                rows={2}
                maxLength={500}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
            )}
          </FormField>
          {category ? (
            <div className="flex items-center gap-2">
              <Checkbox
                id="category-active"
                checked={active}
                onChange={(e) => setActive(e.target.checked)}
              />
              <Label htmlFor="category-active">Visible in the catalogue</Label>
            </div>
          ) : null}
        </div>

        <fieldset className="space-y-3">
          <legend className="text-sm font-medium">Attributes</legend>
          {errors.schema ? <p className="text-xs text-danger">{errors.schema}</p> : null}
          {drafts.map((draft, index) => (
            <div key={index} className="grid gap-3 rounded-md border p-3 sm:grid-cols-6">
              <FormField
                label="Label"
                required
                error={errors[`${index}.label`]}
                className="sm:col-span-2"
              >
                {(control) => (
                  <Input
                    {...control}
                    value={draft.label}
                    maxLength={60}
                    onChange={(e) =>
                      updateDraft(index, {
                        label: e.target.value,
                        key:
                          draft.key && draft.key !== keyFromLabel(draft.label)
                            ? draft.key
                            : keyFromLabel(e.target.value),
                      })
                    }
                  />
                )}
              </FormField>
              <FormField
                label="Key"
                required
                error={errors[`${index}.key`]}
                className="sm:col-span-2"
              >
                {(control) => (
                  <Input
                    {...control}
                    className="font-mono"
                    value={draft.key}
                    maxLength={40}
                    onChange={(e) => updateDraft(index, { key: e.target.value })}
                  />
                )}
              </FormField>
              <FormField label="Type" required className="sm:col-span-2">
                {(control) => (
                  <Select
                    {...control}
                    value={draft.type}
                    onChange={(e) => updateDraft(index, { type: e.target.value as SpecType })}
                  >
                    {Object.entries(TYPE_LABELS).map(([value, label]) => (
                      <option key={value} value={value}>
                        {label}
                      </option>
                    ))}
                  </Select>
                )}
              </FormField>
              {draft.type === "number" ? (
                <FormField label="Unit" error={errors[`${index}.unit`]} className="sm:col-span-2">
                  {(control) => (
                    <Input
                      {...control}
                      value={draft.unit}
                      maxLength={12}
                      onChange={(e) => updateDraft(index, { unit: e.target.value })}
                    />
                  )}
                </FormField>
              ) : null}
              {draft.type === "select" ? (
                <FormField
                  label="Options (comma-separated)"
                  required
                  error={errors[`${index}.options`]}
                  className="sm:col-span-4"
                >
                  {(control) => (
                    <Input
                      {...control}
                      value={draft.options}
                      onChange={(e) => updateDraft(index, { options: e.target.value })}
                    />
                  )}
                </FormField>
              ) : null}
              <div className="flex flex-wrap items-center gap-4 sm:col-span-6">
                <label className="flex items-center gap-2 text-sm">
                  <Checkbox
                    checked={draft.required}
                    onChange={(e) => updateDraft(index, { required: e.target.checked })}
                  />
                  Required
                </label>
                <label className="flex items-center gap-2 text-sm">
                  <Checkbox
                    checked={draft.filterable}
                    onChange={(e) => updateDraft(index, { filterable: e.target.checked })}
                  />
                  Customers can filter by it
                </label>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className="ml-auto"
                  onClick={() => setDrafts((list) => list.filter((_, i) => i !== index))}
                >
                  <Trash2 aria-hidden />
                  Remove
                </Button>
              </div>
            </div>
          ))}
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() =>
              setDrafts((list) => [
                ...list,
                {
                  key: "",
                  label: "",
                  type: "text",
                  unit: "",
                  options: "",
                  required: false,
                  filterable: false,
                },
              ])
            }
          >
            <Plus aria-hidden />
            Add attribute
          </Button>
          {category && category.product_count > 0 ? (
            <p className="text-xs text-muted-foreground">
              Existing products must still match the attributes. Making a new attribute required, or
              removing one that products use, is refused until those products are updated.
            </p>
          ) : null}
        </fieldset>
      </div>
    </Dialog>
  );
}
