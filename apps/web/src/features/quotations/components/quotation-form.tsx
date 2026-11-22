"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { TriangleAlert, Trash2 } from "lucide-react";

import { PageHeader } from "@/components/app/page-header";
import { AccessDenied, EmptyState, ErrorState } from "@/components/feedback/states";
import { useToast } from "@/components/feedback/toaster";
import { FormField } from "@/components/forms/form-field";
import { Button } from "@/components/ui/button";
import { Input, Textarea } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { recommendationsApi } from "@/features/recommendations/api";
import { pickQuotedProduct } from "@/features/recommendations/form-model";
import { can } from "@/features/session/roles";
import { useSession } from "@/features/session/session-provider";
import { ApiError } from "@/lib/api/errors";
import { formatMoney, todayInputValue } from "@/lib/format";
import { useAsync } from "@/lib/use-async";
import { useNow } from "@/lib/use-now";

import {
  quotationsApi,
  type CustomerOption,
  type LineInput,
  type QuotationDetail,
  type QuotationPreview,
} from "../api";
import {
  MAX_LINES,
  MAX_NOTES,
  addProduct,
  hasErrors,
  linesFromItems,
  previewableLines,
  toLineInputs,
  validateQuotationForm,
  type LineDraft,
  type QuotationFormErrors,
} from "../form-model";
import { quotationLabel } from "../query";
import { CustomerPicker, ProductPicker } from "./pickers";

const EXACT = { exact: true } as const;

const PREVIEW_DELAY_MS = 400;
// Keys for lines added in this session; only used in event handlers, never during render.
let keySeed = 0;
const makeKey = () => `line-${++keySeed}`;

type Mode =
  | {
      kind: "create";
      leadId: string | null;
      leadNumber: string | null;
      recommendationId: string | null;
    }
  | { kind: "edit"; quotation: QuotationDetail };

// ------------------------------------------------------------------ entry points

export function NewQuotation() {
  const { user } = useSession();
  const params = useSearchParams();
  const leadId = params.get("lead");
  const customerId = params.get("customer");
  const recommendationId = params.get("recommendation");
  const productId = params.get("product");
  if (!can(user, "quotation:write")) {
    return (
      <>
        <PageHeader title="New quotation" breadcrumbs={crumbs("New")} />
        <AccessDenied description="Quotations are prepared by admins and sales executives." />
      </>
    );
  }
  return (
    <NewQuotationLoader
      key={`${leadId}-${customerId}-${recommendationId}-${productId}`}
      leadId={leadId}
      customerId={customerId}
      recommendationId={recommendationId}
      productId={productId}
    />
  );
}

function NewQuotationLoader({
  leadId,
  customerId,
  recommendationId,
  productId,
}: {
  leadId: string | null;
  customerId: string | null;
  recommendationId: string | null;
  productId: string | null;
}) {
  // A quotation started from a lead (or a customer) is pre-filled with that customer; one
  // started from a recommendation also gets the recommended product as its first line.
  const prefill = useAsync(async () => {
    if (recommendationId) {
      const run = await recommendationsApi.get(recommendationId);
      if (!run.customer_id)
        throw new Error(
          "This recommendation is not for a customer, so it cannot become a quotation.",
        );
      const customer = await quotationsApi.getCustomer(run.customer_id);
      const product = pickQuotedProduct(run, productId);
      return {
        customer,
        leadId: run.lead_id,
        leadNumber: run.lead_number,
        recommendationId: run.id,
        lines: product ? addProduct([], product, makeKey) : [],
      };
    }
    if (leadId) {
      const lead = await quotationsApi.getLead(leadId);
      const customer: CustomerOption = {
        id: lead.customer_id,
        full_name: lead.customer_name,
        company_name: null,
        phone: lead.phone,
        email: lead.email,
      };
      return {
        customer,
        leadId: lead.id,
        leadNumber: lead.lead_number,
        recommendationId: null,
        lines: [],
      };
    }
    if (customerId) {
      return {
        customer: await quotationsApi.getCustomer(customerId),
        leadId: null,
        leadNumber: null,
        recommendationId: null,
        lines: [],
      };
    }
    return { customer: null, leadId: null, leadNumber: null, recommendationId: null, lines: [] };
  }, [leadId, customerId, recommendationId, productId]);

  if (prefill.status === "error") {
    return (
      <>
        <PageHeader title="New quotation" breadcrumbs={crumbs("New")} />
        <ErrorState
          title="Could not load the lead or customer"
          description={prefill.error?.message}
          onRetry={prefill.reload}
        />
      </>
    );
  }
  if (!prefill.data) return <FormSkeleton />;
  return (
    <QuotationEditor
      mode={{
        kind: "create",
        leadId: prefill.data.leadId,
        leadNumber: prefill.data.leadNumber,
        recommendationId: prefill.data.recommendationId,
      }}
      initialCustomer={prefill.data.customer}
      initialLines={prefill.data.lines}
      initialValidUntil=""
      initialNotes=""
    />
  );
}

export function EditQuotation({ id }: { id: string }) {
  const { user } = useSession();
  const quotation = useAsync(() => quotationsApi.get(id), [id]);
  if (!can(user, "quotation:write")) {
    return (
      <>
        <PageHeader title="Edit quotation" breadcrumbs={crumbs("Edit")} />
        <AccessDenied description="Quotations are prepared by admins and sales executives." />
      </>
    );
  }
  if (quotation.status === "error") {
    const notFound = quotation.error instanceof ApiError && quotation.error.status === 404;
    return (
      <>
        <PageHeader title="Edit quotation" breadcrumbs={crumbs("Edit")} />
        {notFound ? (
          <EmptyState
            title="Quotation not found"
            description="It does not exist or belongs to someone else."
          />
        ) : (
          <ErrorState description={quotation.error?.message} onRetry={quotation.reload} />
        )}
      </>
    );
  }
  if (!quotation.data) return <FormSkeleton />;
  const q = quotation.data;
  if (!q.actions.includes("edit")) {
    return (
      <>
        <PageHeader
          title={quotationLabel(q.quotation_number, q.revision)}
          breadcrumbs={crumbs("Edit")}
        />
        <EmptyState
          title="This quotation can no longer be changed"
          description="Only drafts can be edited. Move it back to draft, or create a revision once it has been sent."
          action={
            <Button asChild variant="outline" size="sm">
              <Link href={`/app/quotations/${q.id}`}>Open the quotation</Link>
            </Button>
          }
        />
      </>
    );
  }
  return (
    <QuotationEditor
      key={`${q.id}-${q.version}`}
      mode={{ kind: "edit", quotation: q }}
      initialCustomer={{
        id: q.customer.id,
        full_name: q.customer.full_name,
        company_name: q.customer.company_name,
        phone: q.customer.phone,
        email: q.customer.email,
      }}
      initialLines={linesFromItems(q.items)}
      initialValidUntil={q.valid_until}
      initialNotes={q.notes ?? ""}
    />
  );
}

function crumbs(last: string) {
  return [
    { label: "Dashboard", href: "/app" },
    { label: "Quotations", href: "/app/quotations" },
    { label: last },
  ];
}

function FormSkeleton() {
  return (
    <div className="space-y-4" aria-busy="true" aria-label="Loading">
      <Skeleton className="h-10 w-64" />
      <Skeleton className="h-40" />
      <Skeleton className="h-64" />
    </div>
  );
}

// ------------------------------------------------------------------ editor

interface EditorProps {
  mode: Mode;
  initialCustomer: CustomerOption | null;
  initialLines: LineDraft[];
  initialValidUntil: string;
  initialNotes: string;
}

interface PreviewState {
  key: string;
  data?: QuotationPreview;
  error?: string;
}

function QuotationEditor({
  mode,
  initialCustomer,
  initialLines,
  initialValidUntil,
  initialNotes,
}: EditorProps) {
  const router = useRouter();
  const toast = useToast();
  const today = todayInputValue(useNow());
  const [customer, setCustomer] = useState<CustomerOption | null>(initialCustomer);
  const [lines, setLines] = useState<LineDraft[]>(initialLines);
  const [validUntil, setValidUntil] = useState(initialValidUntil);
  const [notes, setNotes] = useState(initialNotes);
  const [errors, setErrors] = useState<QuotationFormErrors>({ lineErrors: {} });
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  // Server preview: recalculated shortly after the lines change. Nothing is saved.
  const inputs = previewableLines(lines);
  const previewKey = inputs ? JSON.stringify(inputs) : null;
  const [preview, setPreview] = useState<PreviewState | null>(null);
  useEffect(() => {
    if (previewKey === null) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      quotationsApi.preview(JSON.parse(previewKey) as LineInput[], controller.signal).then(
        (data) => setPreview({ key: previewKey, data }),
        (error: unknown) => {
          if (!controller.signal.aborted) {
            setPreview({
              key: previewKey,
              error: error instanceof Error ? error.message : "Could not calculate totals.",
            });
          }
        },
      );
    }, PREVIEW_DELAY_MS);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [previewKey]);
  const current = preview && preview.key === previewKey ? preview : null;
  const totals = current?.data ?? null;

  const existing = mode.kind === "edit" ? mode.quotation : null;
  const editing = existing !== null;
  const title = existing
    ? `Edit ${quotationLabel(existing.quotation_number, existing.revision)}`
    : "New quotation";
  const leadNumber = mode.kind === "edit" ? mode.quotation.lead_number : mode.leadNumber;
  const customerLocked = mode.kind === "edit" || mode.leadId !== null;

  const updateLine = (key: string, patch: Partial<LineDraft>) =>
    setLines((all) => all.map((line) => (line.key === key ? { ...line, ...patch } : line)));

  const save = async () => {
    const found = validateQuotationForm(
      { customerId: customer?.id ?? null, validUntil, notes, lines },
      today,
    );
    setErrors(found);
    setFormError(null);
    if (hasErrors(found)) {
      setFormError("Please fix the highlighted fields.");
      return;
    }
    setSaving(true);
    try {
      const body = {
        valid_until: validUntil || null,
        notes: notes.trim() || null,
        items: toLineInputs(lines),
      };
      const saved =
        mode.kind === "edit"
          ? await quotationsApi.update(mode.quotation.id, {
              ...body,
              version: mode.quotation.version,
            })
          : await quotationsApi.create({
              ...body,
              customer_id: customer?.id ?? "",
              lead_id: mode.leadId,
              recommendation_run_id: mode.recommendationId,
            });
      toast.success(
        editing ? "Quotation saved" : `Quotation ${saved.quotation_number} created`,
        saved.discount_requires_approval
          ? "The discount needs an admin's approval before it can be sent."
          : "Review it, then send it to the customer.",
      );
      router.push(`/app/quotations/${saved.id}`);
    } catch (error) {
      setFormError(saveErrorMessage(error));
      setSaving(false);
    }
  };

  return (
    <>
      <PageHeader
        title={title}
        breadcrumbs={crumbs(editing ? "Edit" : "New")}
        description={leadNumber ? `For lead ${leadNumber}` : undefined}
      />

      <form
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          void save();
        }}
        className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]"
      >
        <div className="space-y-6">
          <section aria-labelledby="customer-heading" className="rounded-lg border bg-card p-5">
            <h2 id="customer-heading" className="sr-only">
              Customer
            </h2>
            <CustomerPicker
              value={customer}
              onChange={setCustomer}
              locked={customerLocked}
              error={errors.customer}
            />
          </section>

          <section
            aria-labelledby="lines-heading"
            className="space-y-4 rounded-lg border bg-card p-5"
          >
            <div className="flex items-baseline justify-between gap-3">
              <h2 id="lines-heading" className="text-sm font-semibold">
                Products
              </h2>
              <span className="text-xs text-muted-foreground">
                {lines.length} of {MAX_LINES} lines
              </span>
            </div>
            <ProductPicker
              disabled={lines.length >= MAX_LINES}
              onPick={(p) =>
                setLines((all) => addProduct(all, { id: p.id, sku: p.sku, name: p.name }, makeKey))
              }
            />
            {errors.lines ? (
              <p role="alert" className="text-xs font-medium text-danger">
                {errors.lines}
              </p>
            ) : null}
            {lines.length > 0 ? (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[40rem] text-sm">
                  <caption className="sr-only">Quotation lines</caption>
                  <thead>
                    <tr className="border-b text-left text-xs text-muted-foreground">
                      <th scope="col" className="py-2 pr-3 font-medium">
                        Product
                      </th>
                      <th scope="col" className="w-24 py-2 pr-3 font-medium">
                        Quantity
                      </th>
                      <th scope="col" className="w-24 py-2 pr-3 font-medium">
                        Discount %
                      </th>
                      <th scope="col" className="py-2 pr-3 text-right font-medium">
                        Unit price
                      </th>
                      <th scope="col" className="py-2 pr-3 text-right font-medium">
                        Line total
                      </th>
                      <th scope="col" className="w-10 py-2">
                        <span className="sr-only">Remove</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {lines.map((line, index) => {
                      const priced = totals?.items[index];
                      const lineErrors = errors.lineErrors[line.key];
                      return (
                        <tr key={line.key} className="border-b align-top last:border-b-0">
                          <td className="py-2 pr-3">
                            <p className="font-medium">{line.name}</p>
                            <p className="font-mono text-xs text-muted-foreground">{line.sku}</p>
                            {priced?.exceeds_discount_limit ? (
                              <p className="mt-1 text-xs font-medium text-warning">
                                Needs approval
                              </p>
                            ) : null}
                          </td>
                          <td className="py-2 pr-3">
                            <Input
                              inputMode="decimal"
                              aria-label={`Quantity for ${line.name}`}
                              aria-invalid={lineErrors?.quantity ? true : undefined}
                              value={line.quantity}
                              onChange={(e) => updateLine(line.key, { quantity: e.target.value })}
                            />
                            {lineErrors?.quantity ? (
                              <p className="mt-1 text-xs text-danger">{lineErrors.quantity}</p>
                            ) : null}
                          </td>
                          <td className="py-2 pr-3">
                            <Input
                              inputMode="decimal"
                              aria-label={`Discount percent for ${line.name}`}
                              aria-invalid={lineErrors?.discountPercent ? true : undefined}
                              placeholder="0"
                              value={line.discountPercent}
                              onChange={(e) =>
                                updateLine(line.key, { discountPercent: e.target.value })
                              }
                            />
                            {lineErrors?.discountPercent ? (
                              <p className="mt-1 text-xs text-danger">
                                {lineErrors.discountPercent}
                              </p>
                            ) : null}
                          </td>
                          <td className="tabular py-2 pr-3 text-right">
                            {priced ? (
                              <>
                                {formatMoney(priced.unit_price, EXACT)}
                                <span className="block text-xs text-muted-foreground">
                                  +{priced.tax_rate}% tax
                                </span>
                              </>
                            ) : (
                              "—"
                            )}
                          </td>
                          <td className="tabular py-2 pr-3 text-right font-medium">
                            {priced ? formatMoney(priced.line_total, EXACT) : "—"}
                          </td>
                          <td className="py-2 text-right">
                            <Button
                              type="button"
                              variant="ghost"
                              size="sm"
                              onClick={() =>
                                setLines((all) => all.filter((l) => l.key !== line.key))
                              }
                            >
                              <Trash2 aria-hidden />
                              <span className="sr-only">Remove {line.name}</span>
                            </Button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="rounded-md border border-dashed px-3 py-6 text-center text-sm text-muted-foreground">
                No products yet. Search above to add the first one.
              </p>
            )}
          </section>

          <section
            aria-labelledby="terms-heading"
            className="grid gap-4 rounded-lg border bg-card p-5 sm:grid-cols-2"
          >
            <h2 id="terms-heading" className="text-sm font-semibold sm:col-span-2">
              Terms
            </h2>
            <FormField
              label="Valid until"
              error={errors.validUntil}
              hint={editing ? undefined : "Leave blank to use the standard validity period."}
            >
              {(control) => (
                <Input
                  {...control}
                  type="date"
                  min={today}
                  value={validUntil}
                  onChange={(e) => setValidUntil(e.target.value)}
                />
              )}
            </FormField>
            <FormField
              label="Notes for the customer"
              className="sm:col-span-2"
              error={errors.notes}
              hint={`${notes.length} / ${MAX_NOTES} characters`}
            >
              {(control) => (
                <Textarea
                  {...control}
                  rows={4}
                  value={notes}
                  maxLength={MAX_NOTES}
                  placeholder="e.g. Includes mounting structure and 25 m of cable."
                  onChange={(e) => setNotes(e.target.value)}
                />
              )}
            </FormField>
          </section>
        </div>

        <aside className="space-y-4 lg:sticky lg:top-20 lg:self-start">
          <section
            aria-labelledby="totals-heading"
            aria-live="polite"
            className="rounded-lg border bg-card p-5"
          >
            <h2 id="totals-heading" className="text-sm font-semibold">
              Totals
            </h2>
            {lines.length === 0 ? (
              <p className="mt-2 text-sm text-muted-foreground">Add a product to see the totals.</p>
            ) : inputs === null ? (
              <p className="mt-2 text-sm text-muted-foreground">
                Fix the highlighted lines to see the totals.
              </p>
            ) : current?.error ? (
              <p role="alert" className="mt-2 text-sm text-danger">
                {current.error}
              </p>
            ) : totals === null ? (
              <p className="mt-2 text-sm text-muted-foreground">Calculating…</p>
            ) : (
              <>
                <dl className="mt-3 space-y-1.5 text-sm">
                  <TotalRow label="Subtotal" value={totals.subtotal} />
                  <TotalRow label="Discount" value={`-${totals.discount_total}`} muted />
                  <TotalRow label="Tax (GST)" value={totals.tax_total} />
                  <div className="flex justify-between border-t pt-2 text-base font-semibold">
                    <dt>Total</dt>
                    <dd className="tabular">{formatMoney(totals.grand_total, EXACT)}</dd>
                  </div>
                </dl>
                {totals.discount_requires_approval ? (
                  <p className="mt-3 flex gap-2 rounded-md bg-warning-subtle px-3 py-2 text-xs">
                    <TriangleAlert aria-hidden className="mt-0.5 size-4 shrink-0" />A discount above{" "}
                    {totals.discount_limit_percent}% needs an admin&apos;s approval before the
                    quotation can be sent.
                  </p>
                ) : null}
              </>
            )}
            <p className="mt-3 border-t pt-3 text-xs text-muted-foreground">
              Calculated by the server from current catalogue prices and tax rates, and calculated
              again when you save. You cannot type a price here.
            </p>
          </section>

          {formError ? (
            <p
              role="alert"
              className="rounded-md bg-danger-subtle px-3 py-2 text-sm font-medium text-danger"
            >
              {formError}
            </p>
          ) : null}
          <div className="flex flex-col gap-2">
            <Button type="submit" disabled={saving}>
              {saving ? "Saving…" : editing ? "Save changes" : "Save as draft"}
            </Button>
            <Button type="button" variant="outline" asChild>
              <Link href={existing ? `/app/quotations/${existing.id}` : "/app/quotations"}>
                Cancel
              </Link>
            </Button>
          </div>
        </aside>
      </form>
    </>
  );
}

function TotalRow({ label, value, muted }: { label: string; value: string; muted?: boolean }) {
  const negative = value.startsWith("-");
  const amount = negative ? value.slice(1) : value;
  return (
    <div className={`flex justify-between ${muted ? "text-muted-foreground" : ""}`}>
      <dt>{label}</dt>
      <dd className="tabular">
        {negative && amount !== "0.00" ? "−" : ""}
        {formatMoney(amount, EXACT)}
      </dd>
    </div>
  );
}

export function saveErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    switch (error.code) {
      case "VERSION_CONFLICT":
        return "Someone else changed this quotation. Reload the page to see their changes.";
      case "QUOTE_NOT_DRAFT":
        return "This quotation is no longer a draft, so it cannot be changed.";
      case "PRODUCT_UNAVAILABLE":
        return `${error.message} Remove it and choose another product.`;
      case "CUSTOMER_NOT_FOUND":
        return "That customer no longer exists. Choose another customer.";
      default:
        return error.message;
    }
  }
  return error instanceof Error ? error.message : "The quotation could not be saved.";
}
