"use client";

import { useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { LoaderCircle } from "lucide-react";

import { PageHeader } from "@/components/app/page-header";
import { AccessDenied } from "@/components/feedback/states";
import { useToast } from "@/components/feedback/toaster";
import { FormField } from "@/components/forms/form-field";
import { Button } from "@/components/ui/button";
import { Checkbox, Input, Select, Textarea } from "@/components/ui/input";
import { can } from "@/features/session/roles";
import { useSession } from "@/features/session/session-provider";
import { ApiError } from "@/lib/api/errors";
import { fromDateInputValue, todayInputValue } from "@/lib/format";
import { useAsync } from "@/lib/use-async";
import { useNow } from "@/lib/use-now";

import { useLeadsRepository } from "../leads-provider";
import { LEAD_SOURCES, LEAD_SOURCE_LABELS } from "../types";
import {
  EMPTY_LEAD_FORM,
  type FieldErrors,
  type LeadFormField,
  type LeadFormValues,
  validateLeadForm,
} from "../validation";

/** API field names → form fields, for server-side validation messages. */
const API_FIELDS: Record<string, LeadFormField> = {
  customer_name: "customerName",
  phone: "phone",
  email: "email",
  city: "city",
  category_slug: "category",
  source: "source",
  estimated_value: "estimatedValue",
  next_follow_up_at: "nextFollowUpDate",
  assigned_to: "assignedTo",
  notes: "notes",
};

const FIELD_ORDER: LeadFormField[] = [
  "customerName",
  "phone",
  "email",
  "city",
  "category",
  "source",
  "estimatedValue",
  "nextFollowUpDate",
  "assignedTo",
  "notes",
];

export function LeadForm() {
  const { user } = useSession();
  const breadcrumbs = [
    { label: "Dashboard", href: "/app" },
    { label: "Leads", href: "/app/leads" },
    { label: "New lead" },
  ];
  if (!can(user, "lead:write")) {
    return (
      <>
        <PageHeader title="New lead" breadcrumbs={breadcrumbs} />
        <AccessDenied description="Only admins and sales executives can create leads." />
      </>
    );
  }
  return (
    <>
      <PageHeader
        title="New lead"
        description="Capture an enquiry from a call, walk-in or referral. Fields marked * are required."
        breadcrumbs={breadcrumbs}
      />
      <LeadFormBody />
    </>
  );
}

function LeadFormBody() {
  const repository = useLeadsRepository();
  const { user } = useSession();
  const router = useRouter();
  const toast = useToast();
  const today = todayInputValue(useNow());
  const canAssignOthers = can(user, "lead:assign");
  const reps = useAsync(() => repository.reps(), []);
  const categories = useAsync(() => repository.categories(), []);

  const [values, setValues] = useState<LeadFormValues>({
    ...EMPTY_LEAD_FORM,
    // A salesperson's new leads default to themself; admins choose.
    assignedTo: canAssignOthers ? "" : user.id,
  });
  const [errors, setErrors] = useState<FieldErrors<LeadFormField>>({});
  const [touched, setTouched] = useState<Partial<Record<LeadFormField, boolean>>>({});
  const [submitting, setSubmitting] = useState(false);
  const formRef = useRef<HTMLFormElement>(null);

  const set = <K extends LeadFormField>(field: K, value: LeadFormValues[K]) => {
    const next = { ...values, [field]: value };
    setValues(next);
    // Re-validate a field as the user fixes it, once it has been visited.
    if (touched[field] || errors[field]) {
      const result = validateLeadForm(next, today, fromDateInputValue);
      setErrors((prev) => ({ ...prev, [field]: result.ok ? undefined : result.errors[field] }));
    }
  };

  const blur = (field: LeadFormField) => {
    setTouched((prev) => ({ ...prev, [field]: true }));
    const result = validateLeadForm(values, today, fromDateInputValue);
    setErrors((prev) => ({ ...prev, [field]: result.ok ? undefined : result.errors[field] }));
  };

  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (submitting) return;
    const result = validateLeadForm(values, today, fromDateInputValue);
    if (!result.ok) {
      setErrors(result.errors);
      const first = FIELD_ORDER.find((f) => result.errors[f]);
      if (first) formRef.current?.querySelector<HTMLElement>(`[name="${first}"]`)?.focus();
      return;
    }
    setSubmitting(true);
    try {
      const lead = await repository.create(result.value);
      toast.success("Lead created", `${lead.customerName} · ${lead.leadNumber}`);
      router.push(`/app/leads/${lead.id}`);
    } catch (error) {
      if (error instanceof ApiError && error.fieldErrors.length > 0) {
        const mapped: FieldErrors<LeadFormField> = {};
        for (const fieldError of error.fieldErrors) {
          const key = API_FIELDS[fieldError.field];
          if (key) mapped[key] = fieldError.message;
        }
        setErrors(mapped);
      }
      toast.error("Could not create the lead", error instanceof Error ? error.message : undefined);
      setSubmitting(false);
    }
  };

  const errorCount = Object.values(errors).filter(Boolean).length;
  // Without lead:assign, the only choices are "me" or the shared pool (the API enforces this).
  const ownerOptions = canAssignOthers
    ? (reps.data ?? [])
    : [{ id: user.id, name: `${user.name} (me)` }];

  return (
    <form ref={formRef} noValidate onSubmit={submit} className="max-w-3xl space-y-6">
      {errorCount > 0 ? (
        <div
          role="alert"
          className="rounded-lg border border-danger/30 bg-danger-subtle px-4 py-3 text-sm text-danger"
        >
          Please fix {errorCount === 1 ? "1 field" : `${errorCount} fields`} before saving.
        </div>
      ) : null}

      <fieldset className="rounded-lg border bg-card p-5">
        <legend className="px-1 text-sm font-semibold">Customer</legend>
        <div className="mt-2 grid gap-4 sm:grid-cols-2">
          <FormField
            label="Customer or business name"
            required
            error={errors.customerName}
            className="sm:col-span-2"
          >
            {(field) => (
              <Input
                {...field}
                name="customerName"
                autoComplete="name"
                value={values.customerName}
                onChange={(e) => set("customerName", e.target.value)}
                onBlur={() => blur("customerName")}
              />
            )}
          </FormField>
          <FormField
            label="Mobile number"
            required
            error={errors.phone}
            hint="10-digit Indian mobile number"
          >
            {(field) => (
              <Input
                {...field}
                name="phone"
                type="tel"
                inputMode="tel"
                autoComplete="tel"
                placeholder="98450 12345"
                value={values.phone}
                onChange={(e) => set("phone", e.target.value)}
                onBlur={() => blur("phone")}
              />
            )}
          </FormField>
          <FormField label="Email" error={errors.email}>
            {(field) => (
              <Input
                {...field}
                name="email"
                type="email"
                autoComplete="email"
                value={values.email}
                onChange={(e) => set("email", e.target.value)}
                onBlur={() => blur("email")}
              />
            )}
          </FormField>
          <FormField label="City or town" required error={errors.city}>
            {(field) => (
              <Input
                {...field}
                name="city"
                autoComplete="address-level2"
                placeholder="Mysuru"
                value={values.city}
                onChange={(e) => set("city", e.target.value)}
                onBlur={() => blur("city")}
              />
            )}
          </FormField>
        </div>
      </fieldset>

      <fieldset className="rounded-lg border bg-card p-5">
        <legend className="px-1 text-sm font-semibold">Opportunity</legend>
        <div className="mt-2 grid gap-4 sm:grid-cols-2">
          <FormField
            label="Interested in"
            required
            error={errors.category}
            hint={
              categories.status === "error" && categories.data === undefined
                ? "Categories could not be loaded. Reload the page to try again."
                : undefined
            }
          >
            {(field) => (
              <Select
                {...field}
                name="category"
                value={values.category}
                onChange={(e) => set("category", e.target.value)}
                onBlur={() => blur("category")}
              >
                <option value="">Choose a category…</option>
                {categories.data?.map((c) => (
                  <option key={c.slug} value={c.slug}>
                    {c.name}
                  </option>
                ))}
              </Select>
            )}
          </FormField>
          <FormField label="Source" required error={errors.source}>
            {(field) => (
              <Select
                {...field}
                name="source"
                value={values.source}
                onChange={(e) => set("source", e.target.value)}
              >
                {LEAD_SOURCES.filter(
                  (s) => s !== "recommendation" && s !== "website" && s !== "assistant",
                ).map((s) => (
                  <option key={s} value={s}>
                    {LEAD_SOURCE_LABELS[s]}
                  </option>
                ))}
              </Select>
            )}
          </FormField>
          <FormField
            label="Estimated value (₹)"
            error={errors.estimatedValue}
            hint="Rough budget or expected order value"
          >
            {(field) => (
              <Input
                {...field}
                name="estimatedValue"
                inputMode="decimal"
                placeholder="1,85,000"
                value={values.estimatedValue}
                onChange={(e) => set("estimatedValue", e.target.value)}
                onBlur={() => blur("estimatedValue")}
              />
            )}
          </FormField>
          <FormField label="Next follow-up" required error={errors.nextFollowUpDate}>
            {(field) => (
              <Input
                {...field}
                name="nextFollowUpDate"
                type="date"
                min={today}
                value={values.nextFollowUpDate}
                onChange={(e) => set("nextFollowUpDate", e.target.value)}
                onBlur={() => blur("nextFollowUpDate")}
              />
            )}
          </FormField>
          <FormField
            label="Owner"
            error={errors.assignedTo}
            hint={
              canAssignOthers && reps.status === "error" && reps.data === undefined
                ? "The sales team could not be loaded. Save it unassigned or reload the page."
                : canAssignOthers
                  ? "Leave unassigned to use the shared pool"
                  : "Keep it yourself or put it in the shared pool. Admins can reassign it."
            }
          >
            {(field) => (
              <Select
                {...field}
                name="assignedTo"
                value={values.assignedTo}
                onChange={(e) => set("assignedTo", e.target.value)}
              >
                <option value="">Unassigned</option>
                {ownerOptions.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name}
                  </option>
                ))}
              </Select>
            )}
          </FormField>
          <div className="flex items-end pb-2">
            <label className="flex items-center gap-2 text-sm">
              <Checkbox
                name="requirementsComplete"
                checked={values.requirementsComplete}
                onChange={(e) => set("requirementsComplete", e.target.checked)}
              />
              All requirements captured
            </label>
          </div>
          <FormField label="Notes" error={errors.notes} className="sm:col-span-2">
            {(field) => (
              <Textarea
                {...field}
                name="notes"
                rows={3}
                value={values.notes}
                onChange={(e) => set("notes", e.target.value)}
                onBlur={() => blur("notes")}
              />
            )}
          </FormField>
        </div>
      </fieldset>

      <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
        <Button variant="outline" asChild>
          <Link href="/app/leads">Cancel</Link>
        </Button>
        <Button type="submit" disabled={submitting}>
          {submitting ? <LoaderCircle aria-hidden className="animate-spin" /> : null}
          {submitting ? "Saving…" : "Create lead"}
        </Button>
      </div>
    </form>
  );
}
