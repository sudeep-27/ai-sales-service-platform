"use client";

import { useMemo, useState } from "react";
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
import { cn } from "@/lib/utils";

import {
  recommendationsApi,
  type Question,
  type Questionnaire,
  type RecommendationCategory,
} from "../api";
import {
  answerSummary,
  firstStepWithError,
  formSteps,
  initialAnswers,
  serverFieldErrors,
  stepErrors,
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
  const steps = useMemo(() => formSteps(form), [form]);
  const reviewIndex = steps.length;
  const [stepIndex, setStepIndex] = useState(0);
  const [answers, setAnswers] = useState<Answers>(() => initialAnswers(form));
  const [errors, setErrors] = useState<AnswerErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [customer, setCustomer] = useState<CustomerOption | null>(null);
  const set = (key: string, value: string | boolean) => setAnswers((a) => ({ ...a, [key]: value }));
  const step = steps[stepIndex];

  const next = () => {
    if (!step) return;
    const found = stepErrors(form, answers, step);
    setErrors(found);
    setFormError(null);
    if (Object.keys(found).length === 0) setStepIndex((i) => i + 1);
  };

  const submit = async () => {
    const found = validateAnswers(form, answers);
    setErrors(found);
    setFormError(null);
    if (Object.keys(found).length > 0) {
      setStepIndex(firstStepWithError(steps, found));
      return;
    }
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
        const fromServer = serverFieldErrors(error.fieldErrors);
        setErrors(fromServer);
        setStepIndex(firstStepWithError(steps, fromServer));
        setFormError("Please check the highlighted answers.");
      } else {
        setFormError(
          error instanceof Error ? error.message : "The recommendation could not be made.",
        );
      }
    }
  };

  const summary = answerSummary(form, toRunInputs(form, answers));

  return (
    <>
      <PageHeader title={form.title} description={form.intro} breadcrumbs={crumbs} />
      <form
        className="max-w-2xl space-y-5 rounded-lg border bg-card p-5"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          if (stepIndex < reviewIndex) next();
          else void submit();
        }}
      >
        <nav aria-label="Steps">
          <ol className="flex flex-wrap gap-2 text-xs">
            {[...steps.map((s) => s.title), "Check and see results"].map((title, i) => (
              <li key={title}>
                <button
                  type="button"
                  aria-current={i === stepIndex ? "step" : undefined}
                  disabled={i > stepIndex}
                  title={i > stepIndex ? "Answer the current step first" : undefined}
                  onClick={() => setStepIndex(i)}
                  className={cn(
                    "rounded-full border px-3 py-1 font-medium focus-visible:outline-2 focus-visible:outline-ring disabled:cursor-not-allowed",
                    i === stepIndex
                      ? "border-primary bg-primary text-primary-foreground"
                      : i < stepIndex
                        ? "bg-secondary text-foreground"
                        : "text-muted-foreground",
                  )}
                >
                  {i + 1}. {title}
                </button>
              </li>
            ))}
          </ol>
        </nav>

        {staff && stepIndex === 0 ? (
          context.data ? (
            <p className="rounded-md border bg-secondary/40 px-3 py-2 text-sm">
              For <span className="font-medium">{context.data.label}</span>
            </p>
          ) : (
            <div className="space-y-1">
              <CustomerPicker value={customer} onChange={setCustomer} locked={false} />
              <p className="text-xs text-muted-foreground">
                Optional: choose the customer to save this on their record, or leave empty to just
                explore.
              </p>
            </div>
          )
        ) : null}

        {step ? (
          <fieldset className="space-y-4">
            <legend className="text-sm font-semibold">{step.title}</legend>
            <div className="grid gap-4 sm:grid-cols-2">
              {step.questions.map((q) => (
                <QuestionField
                  key={q.key}
                  question={q}
                  value={answers[q.key]}
                  error={errors[q.key]}
                  onChange={(v) => set(q.key, v)}
                />
              ))}
            </div>
          </fieldset>
        ) : (
          <section aria-labelledby="review-heading" className="space-y-3">
            <h2 id="review-heading" className="text-sm font-semibold">
              Check your answers
            </h2>
            {summary.length === 0 ? (
              <p className="text-sm text-muted-foreground">No answers yet.</p>
            ) : (
              <dl className="divide-y rounded-md border text-sm">
                {summary.map((a) => (
                  <div key={a.label} className="flex justify-between gap-3 px-3 py-2">
                    <dt className="text-muted-foreground">{a.label}</dt>
                    <dd className="text-right font-medium">{a.value}</dd>
                  </div>
                ))}
              </dl>
            )}
            {staff && !context.data && customer ? (
              <p className="text-sm">
                Saved for <span className="font-medium">{customer.full_name}</span>
              </p>
            ) : null}
          </section>
        )}

        <p className="text-xs text-muted-foreground">
          Recommendations come from transparent rules, not a trained model. The final design and
          price follow a site survey.
        </p>
        {formError ? (
          <p role="alert" className="text-sm font-medium text-danger">
            {formError}
          </p>
        ) : null}
        <div className="flex flex-wrap gap-2">
          {stepIndex > 0 ? (
            <Button type="button" variant="outline" onClick={() => setStepIndex((i) => i - 1)}>
              Back
            </Button>
          ) : null}
          {stepIndex < reviewIndex ? (
            <Button type="submit">Next</Button>
          ) : (
            <Button type="submit" disabled={saving}>
              {saving ? "Working it out…" : "Show recommendations"}
            </Button>
          )}
          <Button type="button" variant="ghost" asChild>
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
  const label =
    q.unit && q.type !== "money"
      ? `${q.label} (${q.unit})`
      : q.type === "money"
        ? `${q.label} (₹)`
        : q.label;
  return (
    <FormField label={label} required={q.required} error={error} hint={q.help ?? undefined}>
      {(control) =>
        q.type === "select" ? (
          <Select
            {...control}
            value={String(value ?? "")}
            onChange={(e) => onChange(e.target.value)}
          >
            {q.required || q.options.some((o) => o.value === q.default) ? null : (
              <option value="">Not sure</option>
            )}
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
