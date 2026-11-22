"use client";

import { useState } from "react";
import Link from "next/link";

import { PageHeader } from "@/components/app/page-header";
import { AccessDenied, ErrorState } from "@/components/feedback/states";
import { useToast } from "@/components/feedback/toaster";
import { Button } from "@/components/ui/button";
import { Checkbox, Input, Label } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { can } from "@/features/session/roles";
import { useSession } from "@/features/session/session-provider";
import { ApiError } from "@/lib/api/errors";
import { useAsync } from "@/lib/use-async";
import { cn } from "@/lib/utils";

import { recommendationsApi, type RecommenderSettings } from "../api";
import {
  defaultWeightInputs,
  toSettingsUpdate,
  toWeightInputs,
  weightInputErrors,
  weightsTotal,
  type WeightInputs,
} from "../form-model";

const crumbs = [
  { label: "Dashboard", href: "/app" },
  { label: "Recommendations", href: "/app/recommend" },
  { label: "Scoring weights" },
];

export function ScoringSettingsPage() {
  const { user } = useSession();
  const settings = useAsync(() => recommendationsApi.settings(), []);
  if (!can(user, "catalog:manage")) {
    return (
      <>
        <PageHeader title="Scoring weights" breadcrumbs={crumbs} />
        <div className="rounded-lg border bg-card">
          <AccessDenied description="Scoring weights are set by catalogue managers (admins)." />
        </div>
      </>
    );
  }
  if (settings.status === "error" && !settings.data) {
    return (
      <>
        <PageHeader title="Scoring weights" breadcrumbs={crumbs} />
        <ErrorState description={settings.error?.message} onRetry={settings.reload} />
      </>
    );
  }
  if (!settings.data) return <Skeleton className="h-96" />;
  return <SettingsForm key={JSON.stringify(settings.data)} initial={settings.data} />;
}

function SettingsForm({ initial }: { initial: RecommenderSettings }) {
  const toast = useToast();
  const [current, setCurrent] = useState(initial);
  const [inputs, setInputs] = useState<WeightInputs>(() => toWeightInputs(initial));
  const [exclude, setExclude] = useState(initial.exclude_out_of_stock);
  const [serverErrors, setServerErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const errors = { ...weightInputErrors(inputs), ...serverErrors };
  const invalid = Object.keys(weightInputErrors(inputs)).length > 0;

  const setWeight = (category: string, key: string, value: string) => {
    setServerErrors({});
    setInputs((all) => ({ ...all, [category]: { ...all[category], [key]: value } }));
  };

  const save = async () => {
    if (invalid) {
      setFormError("Fix the highlighted categories first.");
      return;
    }
    setSaving(true);
    setFormError(null);
    try {
      const saved = await recommendationsApi.saveSettings(toSettingsUpdate(inputs, exclude));
      setCurrent(saved);
      setInputs(toWeightInputs(saved));
      setExclude(saved.exclude_out_of_stock);
      toast.success(
        "Weights saved",
        "New recommendations use them; earlier ones keep the weights they used.",
      );
    } catch (error) {
      if (error instanceof ApiError && error.fieldErrors.length > 0) {
        setServerErrors(
          Object.fromEntries(
            error.fieldErrors.map((e) => [e.field.replace(/^weights\./, ""), e.message]),
          ),
        );
        setFormError("Some weights were not accepted.");
      } else {
        setFormError(error instanceof Error ? error.message : "The weights could not be saved.");
      }
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <PageHeader
        title="Scoring weights"
        description="How much each factor counts when products are ranked. Hard limits (fit, budget, stock) always apply first; weights only order the products that pass them."
        breadcrumbs={crumbs}
      />
      <form
        className="max-w-3xl space-y-6"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        {current.categories.map((category) => {
          const values = inputs[category.category] ?? {};
          const total = weightsTotal(values);
          const error = errors[category.category];
          return (
            <fieldset key={category.category} className="rounded-lg border bg-card p-5">
              <legend className="px-1 text-sm font-semibold">
                {category.label}
                {category.customised ? (
                  <span className="ml-2 text-xs font-normal text-muted-foreground">
                    (customised)
                  </span>
                ) : null}
              </legend>
              <div className="grid gap-3 sm:grid-cols-2">
                {category.factors.map((factor) => {
                  const id = `w-${category.category}-${factor.key}`;
                  return (
                    <div key={factor.key} className="flex items-center justify-between gap-3">
                      <Label htmlFor={id} className="font-normal">
                        {factor.label}
                        <span className="block text-xs text-muted-foreground">
                          default {Math.round(factor.default_weight * 1000) / 10}%
                        </span>
                      </Label>
                      <div className="flex items-center gap-1">
                        <Input
                          id={id}
                          inputMode="decimal"
                          className="w-20 text-right tabular-nums"
                          maxLength={5}
                          value={values[factor.key] ?? ""}
                          aria-invalid={error ? true : undefined}
                          onChange={(e) => setWeight(category.category, factor.key, e.target.value)}
                        />
                        <span aria-hidden className="text-sm text-muted-foreground">
                          %
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>
              <div className="mt-4 flex flex-wrap items-center justify-between gap-2 text-sm">
                <span
                  className={cn("tabular-nums", total !== 100 && "font-medium text-danger")}
                  aria-live="polite"
                >
                  Total {total}% {total === 100 ? "✓" : "(must be 100%)"}
                </span>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() =>
                    setInputs((all) => ({
                      ...all,
                      [category.category]: defaultWeightInputs(category),
                    }))
                  }
                >
                  Use the defaults
                </Button>
              </div>
              {error ? (
                <p role="alert" className="mt-2 text-sm text-danger">
                  {error}
                </p>
              ) : null}
            </fieldset>
          );
        })}

        <div className="rounded-lg border bg-card p-5">
          <div className="flex items-start gap-2">
            <Checkbox
              id="exclude-oos"
              checked={exclude}
              onChange={(e) => setExclude(e.target.checked)}
            />
            <Label htmlFor="exclude-oos" className="font-normal">
              Leave out products that are out of stock
              <span className="block text-xs text-muted-foreground">
                Recommended{current.default_exclude_out_of_stock ? " (the default)" : ""}. When off,
                they are shown with a warning and score lower on availability.
              </span>
            </Label>
          </div>
        </div>

        {formError ? (
          <p role="alert" className="text-sm font-medium text-danger">
            {formError}
          </p>
        ) : null}
        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="submit"
            disabled={saving || invalid}
            aria-describedby={invalid ? "weights-invalid" : undefined}
          >
            {saving ? "Saving…" : "Save weights"}
          </Button>
          <Button type="button" variant="ghost" asChild>
            <Link href="/app/recommend">Back</Link>
          </Button>
          {invalid ? (
            <span id="weights-invalid" className="text-xs font-medium text-danger">
              Each category must add up to 100% before saving.
            </span>
          ) : null}
          <span className="text-xs text-muted-foreground">Rules {current.ruleset_version}</span>
        </div>
      </form>
    </>
  );
}
