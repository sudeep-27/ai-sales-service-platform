"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ImagePlus, Trash2 } from "lucide-react";

import { PageHeader } from "@/components/app/page-header";
import { AccessDenied, ErrorState } from "@/components/feedback/states";
import { FormField } from "@/components/forms/form-field";
import { useToast } from "@/components/feedback/toaster";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox, Input, Label, Select, Textarea } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { can } from "@/features/session/roles";
import { useSession } from "@/features/session/session-provider";
import { ApiError } from "@/lib/api/errors";
import type { Category, ProductDetail, SpecField, UnitOfMeasure } from "@/lib/api/types";
import { useAsync } from "@/lib/use-async";

import { createProduct, getProduct, listCategories, updateProduct } from "../api";
import {
  EMPTY_PRODUCT_FORM,
  MAX_IMAGES,
  fromProduct,
  normaliseFieldPath,
  slugify,
  toCreatePayload,
  toUpdatePayload,
  validateProductForm,
  type FormErrors,
  type ProductFormValues,
} from "../product-form-model";

export function ProductFormPage({ productId }: { productId?: string }) {
  const { user } = useSession();
  const categories = useAsync(() => listCategories(true), []);
  const product = useAsync<ProductDetail | null>(
    () => (productId ? getProduct(productId) : Promise.resolve(null)),
    [productId ?? null],
  );
  const title = productId ? "Edit product" : "New product";
  const crumbs = [{ label: "Products", href: "/app/products" }, { label: title }];

  if (!can(user, "catalog:manage")) {
    return (
      <>
        <PageHeader title={title} breadcrumbs={crumbs} />
        <AccessDenied description="Only catalogue managers can add or edit products." />
      </>
    );
  }
  const failed = categories.status === "error" || product.status === "error";
  if (failed && (!categories.data || product.data === undefined)) {
    return (
      <>
        <PageHeader title={title} breadcrumbs={crumbs} />
        <div className="rounded-lg border bg-card">
          <ErrorState
            description={(categories.error ?? product.error)?.message}
            onRetry={() => {
              categories.reload();
              product.reload();
            }}
          />
        </div>
      </>
    );
  }
  if (!categories.data || product.data === undefined) {
    return <Skeleton className="h-[32rem] w-full" />;
  }
  return (
    <ProductForm
      key={product.data?.version ?? "new"}
      categories={categories.data}
      product={product.data}
      title={title}
      crumbs={crumbs}
    />
  );
}

interface ProductFormProps {
  categories: Category[];
  product: ProductDetail | null;
  title: string;
  crumbs: { label: string; href?: string }[];
}

function ProductForm({ categories, product, title, crumbs }: ProductFormProps) {
  const router = useRouter();
  const toast = useToast();
  const mode = product ? "edit" : "create";
  const original = useMemo(() => (product ? fromProduct(product) : EMPTY_PRODUCT_FORM), [product]);
  const [values, setValues] = useState<ProductFormValues>(original);
  const [slugTouched, setSlugTouched] = useState(mode === "edit");
  const [errors, setErrors] = useState<FormErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const category = categories.find((c) => c.id === values.categoryId);
  const schema: SpecField[] = category?.spec_schema ?? [];
  const set = <K extends keyof ProductFormValues>(key: K, value: ProductFormValues[K]) =>
    setValues((v) => ({ ...v, [key]: value }));

  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const found = validateProductForm(values, schema, mode);
    setErrors(found);
    setFormError(null);
    if (Object.keys(found).length > 0) {
      setFormError("Please fix the highlighted fields.");
      return;
    }
    setSaving(true);
    try {
      const saved = product
        ? await updateProduct(
            product.id,
            toUpdatePayload(values, schema, original, product.version),
          )
        : await createProduct(toCreatePayload(values, schema));
      toast.success(product ? "Product saved" : "Product created");
      router.push(`/app/products/${saved.id}`);
    } catch (error) {
      if (error instanceof ApiError) {
        const mapped: FormErrors = {};
        for (const fieldError of error.fieldErrors)
          mapped[normaliseFieldPath(fieldError.field)] = fieldError.message;
        setErrors(mapped);
        setFormError(
          error.code === "VERSION_CONFLICT"
            ? "Someone else saved this product while you were editing. Reload to see their changes."
            : (error.detail ?? error.title),
        );
      } else {
        setFormError("The product could not be saved. Please try again.");
      }
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={submit} noValidate>
      <PageHeader
        title={title}
        breadcrumbs={crumbs}
        actions={
          <>
            <Button variant="outline" asChild>
              <Link href={product ? `/app/products/${product.id}` : "/app/products"}>Cancel</Link>
            </Button>
            <Button type="submit" disabled={saving}>
              {saving ? "Saving…" : mode === "create" ? "Create product" : "Save changes"}
            </Button>
          </>
        }
      />
      {formError ? (
        <p
          role="alert"
          className="mb-4 rounded-md bg-danger-subtle px-3 py-2 text-sm font-medium text-danger"
        >
          {formError}
        </p>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <Card>
            <CardHeader>
              <CardTitle>Basics</CardTitle>
            </CardHeader>
            <CardContent className="grid gap-4 sm:grid-cols-2">
              <FormField label="Category" required error={errors.category_id}>
                {(control) => (
                  <Select
                    {...control}
                    value={values.categoryId}
                    onChange={(e) => set("categoryId", e.target.value)}
                  >
                    <option value="">Choose…</option>
                    {categories
                      .filter((c) => c.is_active || c.id === original.categoryId)
                      .map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.name}
                        </option>
                      ))}
                  </Select>
                )}
              </FormField>
              <FormField
                label="SKU"
                required
                error={errors.sku}
                hint={
                  mode === "edit"
                    ? "The SKU cannot change once created."
                    : "Capital letters, digits and hyphens."
                }
              >
                {(control) => (
                  <Input
                    {...control}
                    value={values.sku}
                    disabled={mode === "edit"}
                    maxLength={40}
                    onChange={(e) => set("sku", e.target.value.toUpperCase())}
                  />
                )}
              </FormField>
              <FormField label="Name" required error={errors.name} className="sm:col-span-2">
                {(control) => (
                  <Input
                    {...control}
                    value={values.name}
                    maxLength={160}
                    onChange={(e) => {
                      const name = e.target.value;
                      setValues((v) => ({
                        ...v,
                        name,
                        slug: slugTouched ? v.slug : slugify(name),
                      }));
                    }}
                  />
                )}
              </FormField>
              <FormField
                label="URL slug"
                required
                error={errors.slug}
                hint="Used in the product's web address."
              >
                {(control) => (
                  <Input
                    {...control}
                    value={values.slug}
                    maxLength={80}
                    onChange={(e) => {
                      setSlugTouched(true);
                      set("slug", e.target.value.toLowerCase());
                    }}
                  />
                )}
              </FormField>
              <FormField label="Unit" required error={errors.unit_of_measure}>
                {(control) => (
                  <Select
                    {...control}
                    value={values.unitOfMeasure}
                    onChange={(e) => set("unitOfMeasure", e.target.value as UnitOfMeasure)}
                  >
                    <option value="unit">Unit</option>
                    <option value="set">Set</option>
                    <option value="metre">Metre</option>
                  </Select>
                )}
              </FormField>
              <FormField label="Brand" error={errors.brand}>
                {(control) => (
                  <Input
                    {...control}
                    value={values.brand}
                    maxLength={80}
                    onChange={(e) => set("brand", e.target.value)}
                  />
                )}
              </FormField>
              <FormField label="Model" error={errors.model}>
                {(control) => (
                  <Input
                    {...control}
                    value={values.model}
                    maxLength={80}
                    onChange={(e) => set("model", e.target.value)}
                  />
                )}
              </FormField>
              <FormField label="Description" error={errors.description} className="sm:col-span-2">
                {(control) => (
                  <Textarea
                    {...control}
                    rows={4}
                    maxLength={5000}
                    value={values.description}
                    onChange={(e) => set("description", e.target.value)}
                  />
                )}
              </FormField>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Specifications</CardTitle>
              <CardDescription>
                {category
                  ? `Attributes defined for ${category.name}.`
                  : "Choose a category to see its attributes."}
              </CardDescription>
            </CardHeader>
            <CardContent className="grid gap-4 sm:grid-cols-2">
              {category && schema.length === 0 ? (
                <p className="text-sm text-muted-foreground sm:col-span-2">
                  This category has no attributes.
                </p>
              ) : null}
              {schema.map((field) => (
                <SpecInput
                  key={field.key}
                  field={field}
                  value={values.specs[field.key] ?? ""}
                  error={errors[`specifications.${field.key}`]}
                  onChange={(value) =>
                    setValues((v) => ({ ...v, specs: { ...v.specs, [field.key]: value } }))
                  }
                />
              ))}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Images</CardTitle>
              <CardDescription>
                Secure (https) links to product photos, in display order.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              {errors.images ? (
                <p className="text-xs font-medium text-danger">{errors.images}</p>
              ) : null}
              {values.images.map((image, index) => (
                <fieldset
                  key={index}
                  className="grid gap-3 rounded-md border p-3 sm:grid-cols-[1fr_1fr_auto]"
                >
                  <legend className="sr-only">Image {index + 1}</legend>
                  <FormField
                    label={`Image ${index + 1} link`}
                    required
                    error={errors[`images.${index}.url`]}
                  >
                    {(control) => (
                      <Input
                        {...control}
                        type="url"
                        placeholder="https://"
                        value={image.url}
                        onChange={(e) =>
                          setValues((v) => ({
                            ...v,
                            images: v.images.map((img, i) =>
                              i === index ? { ...img, url: e.target.value } : img,
                            ),
                          }))
                        }
                      />
                    )}
                  </FormField>
                  <FormField
                    label="Description (alt text)"
                    required
                    error={errors[`images.${index}.alt_text`]}
                  >
                    {(control) => (
                      <Input
                        {...control}
                        value={image.altText}
                        maxLength={200}
                        onChange={(e) =>
                          setValues((v) => ({
                            ...v,
                            images: v.images.map((img, i) =>
                              i === index ? { ...img, altText: e.target.value } : img,
                            ),
                          }))
                        }
                      />
                    )}
                  </FormField>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    className="self-end"
                    onClick={() =>
                      setValues((v) => ({ ...v, images: v.images.filter((_, i) => i !== index) }))
                    }
                  >
                    <Trash2 aria-hidden />
                    <span className="sr-only">Remove image {index + 1}</span>
                  </Button>
                </fieldset>
              ))}
              <Button
                type="button"
                variant="outline"
                disabled={values.images.length >= MAX_IMAGES}
                onClick={() =>
                  setValues((v) => ({ ...v, images: [...v.images, { url: "", altText: "" }] }))
                }
              >
                <ImagePlus aria-hidden />
                Add image
              </Button>
            </CardContent>
          </Card>
        </div>

        <div className="space-y-4">
          <Card>
            <CardHeader>
              <CardTitle>Price</CardTitle>
              {mode === "edit" ? (
                <CardDescription>
                  Change the price from the product page so it is kept in the history.
                </CardDescription>
              ) : null}
            </CardHeader>
            <CardContent className="grid gap-4">
              <FormField label="Price (₹, excl. tax)" required error={errors.current_price}>
                {(control) => (
                  <Input
                    {...control}
                    inputMode="decimal"
                    disabled={mode === "edit"}
                    value={values.price}
                    onChange={(e) => set("price", e.target.value.trim())}
                  />
                )}
              </FormField>
              <FormField
                label="Tax rate (%)"
                required
                error={errors.tax_rate}
                hint="Use the rate that applies to this product."
              >
                {(control) => (
                  <Input
                    {...control}
                    inputMode="decimal"
                    disabled={mode === "edit"}
                    value={values.taxRate}
                    onChange={(e) => set("taxRate", e.target.value.trim())}
                  />
                )}
              </FormField>
              <FormField label="Warranty (months)" required error={errors.warranty_months}>
                {(control) => (
                  <Input
                    {...control}
                    inputMode="numeric"
                    value={values.warrantyMonths}
                    onChange={(e) => set("warrantyMonths", e.target.value.trim())}
                  />
                )}
              </FormField>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Installation</CardTitle>
            </CardHeader>
            <CardContent className="grid gap-4">
              <div className="flex items-center gap-2">
                <Checkbox
                  id="installation-required"
                  checked={values.installationRequired}
                  onChange={(e) => set("installationRequired", e.target.checked)}
                />
                <Label htmlFor="installation-required">Needs professional installation</Label>
              </div>
              <FormField
                label="Installation charge (₹, excl. tax)"
                required
                error={errors.installation_charge}
              >
                {(control) => (
                  <Input
                    {...control}
                    inputMode="decimal"
                    disabled={!values.installationRequired}
                    value={values.installationCharge}
                    onChange={(e) => set("installationCharge", e.target.value.trim())}
                  />
                )}
              </FormField>
              <FormField
                label="Requirements"
                error={errors.installation_notes}
                hint="e.g. roof access, power point nearby."
              >
                {(control) => (
                  <Textarea
                    {...control}
                    rows={3}
                    maxLength={2000}
                    disabled={!values.installationRequired}
                    value={values.installationNotes}
                    onChange={(e) => set("installationNotes", e.target.value)}
                  />
                )}
              </FormField>
              <div className="grid gap-4 sm:grid-cols-[10rem_minmax(0,1fr)]">
                <FormField
                  label="Maintenance every (months)"
                  error={errors.maintenance_interval_months}
                  hint="Blank = no routine maintenance."
                >
                  {(control) => (
                    <Input
                      {...control}
                      inputMode="numeric"
                      value={values.maintenanceMonths}
                      onChange={(e) => set("maintenanceMonths", e.target.value.trim())}
                    />
                  )}
                </FormField>
                <FormField
                  label="Maintenance task"
                  error={errors.maintenance_task}
                  hint="Scheduled for each installed unit, e.g. filter check and replacement."
                >
                  {(control) => (
                    <Input
                      {...control}
                      maxLength={120}
                      value={values.maintenanceTask}
                      onChange={(e) => set("maintenanceTask", e.target.value)}
                    />
                  )}
                </FormField>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Stock and visibility</CardTitle>
            </CardHeader>
            <CardContent className="grid gap-4">
              <div className="flex items-center gap-2">
                <Checkbox
                  id="is-stocked"
                  checked={values.isStocked}
                  onChange={(e) => set("isStocked", e.target.checked)}
                />
                <Label htmlFor="is-stocked">Tracked in stock (untick for services)</Label>
              </div>
              <FormField
                label="Low-stock alert at"
                required
                error={errors.low_stock_threshold}
                hint="Admins are notified when availability falls to this number. 0 = no alert."
              >
                {(control) => (
                  <Input
                    {...control}
                    inputMode="numeric"
                    disabled={!values.isStocked}
                    value={values.lowStockThreshold}
                    onChange={(e) => set("lowStockThreshold", e.target.value.trim())}
                  />
                )}
              </FormField>
              <div className="flex items-center gap-2">
                <Checkbox
                  id="is-published"
                  checked={values.isPublished}
                  onChange={(e) => set("isPublished", e.target.checked)}
                />
                <Label htmlFor="is-published">Published in the catalogue</Label>
              </div>
            </CardContent>
          </Card>
        </div>
      </div>
    </form>
  );
}

function SpecInput({
  field,
  value,
  error,
  onChange,
}: {
  field: SpecField;
  value: string;
  error: string | undefined;
  onChange: (value: string) => void;
}) {
  const label = field.unit ? `${field.label} (${field.unit})` : field.label;
  return (
    <FormField label={label} required={field.required} error={error}>
      {(control) =>
        field.type === "select" ? (
          <Select {...control} value={value} onChange={(e) => onChange(e.target.value)}>
            <option value="">Not set</option>
            {(field.options ?? []).map((option) => (
              <option key={option} value={option}>
                {option}
              </option>
            ))}
          </Select>
        ) : field.type === "boolean" ? (
          <Select {...control} value={value} onChange={(e) => onChange(e.target.value)}>
            <option value="">Not set</option>
            <option value="true">Yes</option>
            <option value="false">No</option>
          </Select>
        ) : (
          <Input
            {...control}
            inputMode={field.type === "number" ? "decimal" : undefined}
            maxLength={200}
            value={value}
            onChange={(e) => onChange(e.target.value)}
          />
        )
      }
    </FormField>
  );
}
