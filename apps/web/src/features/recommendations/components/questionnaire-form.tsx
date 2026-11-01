"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";

import { PageHeader } from "@/components/app/page-header";
import { AccessDenied, EmptyState, ErrorState } from "@/components/feedback/states";
import { FormField } from "@/components/forms/form-field";
import { Button } from "@/components/ui/button";
import { Checkbox, Input, Label, Select } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import type { CustomerOption } from "@/features/quotations/api";
import { CustomerPicker } from "@/features/quotations/components/pickers";
import { can } from "@/features/session/roles";
import { useSession } from "@/features/session/session-provider";
import { ApiError } from "@/lib/api/errors";
import { useAsync } from "@/lib/use-async";

import { recommendationsApi, type Question, type Questionnaire, type RecommendationCategory } from "../api";
import {
  initialAnswers,
  serverFieldErrors,
  toRunInputs,
  validateAnswers,
  type AnswerErrors,
  type Answers,
} from "../form-model";
import { useRecommendationContext } from "./recommend-home";

export function QuestionnairePage({ category }: { category: string }) {
  const { user } = useSession();
  const forms = useAsync(() => recommendationsApi.questionnaires(), []);
  const crumbs = [
    { label: "Dashboard", href: "/app" },
    { label: "Recommendations", href: "/app/recommend" },
    { label: forms.data?.find((f) => f.category === category)?.title ?? "Questions" },
  ];
  if (!can(user, "recommendation:run")) {
    return (
      <>
        <PageHeader title="Recommendations" breadcrumbs={crumbs} />
        <AccessDenied description="Recommendations are for customers, sales executives and admins." />
      </>
    );
  }
  if (forms.status === "error" && !forms.data) {
    return (
      <>
        <PageHeader title="Recommendations" breadcrumbs={crumbs} />
        <ErrorState description={forms.error?.message} onRetry={forms.reload} />
      </>
    );
  }
  if (!forms.data) return <Skeleton className="h-96" />;
  const form = forms.data.find((f) => f.category === category);
  if (!form) {
    return (
      <>
        <PageHeader title="Not available" breadcrumbs={crumbs} />
        <EmptyState
          title="No questionnaire for this category"
          description="Choose solar, CCTV or water purifiers."
          action={
            <Button asChild variant="outline" size="sm">
              <Link href="/app/recommend">Back to recommendations</Link>
            </Button>
          }
        />
      </>
    );
  }
  return <QuestionnaireForm key={form.category} form={form} crumbs={crumbs} />;
}

function QuestionnaireForm({
  form,
  crumbs,
}: {
  form: Questionnaire;
  crumbs: { label: string; href?: string }[];
}) {
  const { user } = useSession();
  const staff = user.role !== "customer";
  const router = useRouter();
  const { context, leadId, customerId } = useRecommendationContext();
  const [answers, setAnswers] = useState<Answers>(() => initialAnswers(form));
  const [errors, setErrors] = useState<AnswerErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [customer, setCustomer] = useState<CustomerOption | null>(null);
  const set = (key: string, value: string | boolean) => setAnswers((a) => ({ ...a, [key]: value }));

  const submit = async () => {
    const found = validateAnswers(form, answers);
    setErrors(found);
    setFormError(null);
    if (Object.keys(found).length > 0) return;
    setSaving(true);
    const forCustomer = customer?.id ?? customerId;
    try {
      const run = await recommendationsApi.run(form.category as RecommendationCategory, {
        inputs: toRunInputs(form, answers),
        ...(staff && leadId ? { lead_id: leadId } : {}),
        ...(staff && !leadId && forCustomer ? { customer_id: forCustomer } : {}),
      });
      router.push(`/app/recommend/runs/${run.id}`);
    } catch (error) {
      setSaving(false);
      if (error instanceof ApiError && error.fieldErrors.length > 0) {
        setErrors(serverFieldErrors(error.fieldErrors));
        setFormError("Please check the highlighted answers.");
      } else {
        setFormError(error instanceof Error ? error.message : "The recommendation could not be made.");
      }
    }
  };

  return (
    <>
      <PageHeader title={form.title} description={form.intro} breadcrumbs={crumbs} />
      <form
        className="max-w-2xl space-y-5 rounded-lg border bg-card p-5"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        {staff ? (
          context.data ? (
            <p className="rounded-md border bg-secondary/40 px-3 py-2 text-sm">
              For <span className="font-medium">{context.data.label}</span>
            </p>
          ) : (
            <div className="space-y-1">
              <CustomerPicker value={customer} onChange={setCustomer} locked={false} />
              <p className="text-xs text-muted-foreground">
                Optional: choose the customer to save this on their record, or leave empty to just explore.
              </p>
            </div>
          )
        ) : null}

        <div className="grid gap-4 sm:grid-cols-2">
          {form.questions.map((q) => (
            <QuestionField key={q.key} question={q} value={answers[q.key]} error={errors[q.key]} onChange={(v) => set(q.key, v)} />
          ))}
        </div>

        <p className="text-xs text-muted-foreground">
          Recommendations are estimates from transparent rules. The final design and price follow a site survey.
        </p>
        {formError ? (
          <p role="alert" className="text-sm font-medium text-danger">
            {formError}
          </p>
        ) : null}
        <div className="flex flex-wrap gap-2">
          <Button type="submit" disabled={saving}>
            {saving ? "Working it out…" : "Show recommendations"}
          </Button>
          <Button type="button" variant="outline" asChild>
            <Link href="/app/recommend">Cancel</Link>
          </Button>
        </div>
      </form>
    </>
  );
}

function QuestionField({
  question: q,
  value,
  error,
  onChange,
}: {
  question: Question;
  value: string | boolean | undefined;
  error: string | undefined;
  onChange: (value: string | boolean) => void;
}) {
  if (q.type === "boolean") {
    const id = `q-${q.key}`;
    return (
      <div className="flex items-center gap-2 self-end pb-2">
        <Checkbox id={id} checked={value === true} onChange={(e) => onChange(e.target.checked)} />
        <Label htmlFor={id}>{q.label}</Label>
      </div>
    );
  }
  const label = q.unit && q.type !== "money" ? `${q.label} (${q.unit})` : q.type === "money" ? `${q.label} (₹)` : q.label;
  return (
    <FormField label={label} required={q.required} error={error} hint={q.help ?? undefined}>
      {(control) =>
        q.type === "select" ? (
          <Select {...control} value={String(value ?? "")} onChange={(e) => onChange(e.target.value)}>
            {q.required ? null : <option value="">Not sure</option>}
            {q.options.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </Select>
        ) : (
          <Input
            {...control}
            inputMode={q.type === "text" ? "text" : q.type === "integer" ? "numeric" : "decimal"}
            maxLength={q.type === "text" ? 60 : 14}
            value={String(value ?? "")}
            onChange={(e) => onChange(e.target.value)}
          />
        )
      }
    </FormField>
  );
}
