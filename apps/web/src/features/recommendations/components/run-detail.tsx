"use client";

import { useState } from "react";
import Link from "next/link";
import { FileText, MessageSquareQuote, RotateCcw, TriangleAlert, Users } from "lucide-react";

import { PageHeader } from "@/components/app/page-header";
import { EmptyState, ErrorState } from "@/components/feedback/states";
import { useToast } from "@/components/feedback/toaster";
import { FormField } from "@/components/forms/form-field";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Checkbox, Label, Textarea } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useSession } from "@/features/session/session-provider";
import { ApiError } from "@/lib/api/errors";
import { formatDateTime, formatMoney } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

import {
  recommendationsApi,
  type ExcludedProduct,
  type RecommendedProduct,
  type RunDetail,
} from "../api";
import {
  MAX_COMPARE,
  answerSummary,
  availabilityText,
  comparisonRows,
  factorPoints,
  quotationHref,
  scorePercent,
  toggleCompare,
  weightPercent,
} from "../form-model";

export function RunDetailPage({ id }: { id: string }) {
  const run = useAsync(() => recommendationsApi.get(id), [id]);
  const forms = useAsync(() => recommendationsApi.questionnaires(), []);
  const crumbs = [
    { label: "Dashboard", href: "/app" },
    { label: "Recommendations", href: "/app/recommend" },
    { label: run.data ? `${run.data.category_name} result` : "Result" },
  ];
  if (run.status === "error" && !run.data) {
    const notFound = run.error instanceof ApiError && run.error.status === 404;
    return (
      <>
        <PageHeader
          title={notFound ? "Recommendation not found" : "Recommendation"}
          breadcrumbs={crumbs}
        />
        {notFound ? (
          <EmptyState
            title="This recommendation is not available"
            description="It does not exist or belongs to someone else."
          />
        ) : (
          <ErrorState description={run.error?.message} onRetry={run.reload} />
        )}
      </>
    );
  }
  if (!run.data) {
    return (
      <div className="space-y-4" aria-busy="true" aria-label="Loading recommendation">
        <Skeleton className="h-10 w-72" />
        <Skeleton className="h-64" />
      </div>
    );
  }
  const r = run.data;
  const form = forms.data?.find((f) => f.category === r.category);
  return (
    <RunView
      run={r}
      answers={answerSummary(form, r.inputs)}
      crumbs={crumbs}
      onChanged={run.reload}
    />
  );
}

function RunView({
  run,
  answers,
  crumbs,
  onChanged,
}: {
  run: RunDetail;
  answers: { label: string; value: string }[];
  crumbs: { label: string; href?: string }[];
  onChanged: () => void;
}) {
  const { user } = useSession();
  const isCustomer = user.role === "customer";
  const [asking, setAsking] = useState(false);
  const [compared, setCompared] = useState<string[]>([]);
  const top = run.recommendations[0];
  const comparedProducts = run.recommendations.filter((r) => compared.includes(r.product_id));
  const canQuote = run.actions.includes("start_quotation");
  const who = [
    run.customer_name && !isCustomer ? `for ${run.customer_name}` : null,
    run.created_by_name && !isCustomer ? `by ${run.created_by_name}` : null,
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <>
      <PageHeader
        title={`${run.category_name} recommendation`}
        description={`${formatDateTime(run.created_at)}${who ? ` · ${who}` : ""}`}
        breadcrumbs={crumbs}
        meta={run.quote_requested_at ? <Badge variant="outline">Quote requested</Badge> : null}
        actions={
          <div className="flex flex-wrap gap-2">
            {run.actions.includes("request_quote") ? (
              <Button onClick={() => setAsking(true)}>
                <MessageSquareQuote aria-hidden />
                Request a quote
              </Button>
            ) : null}
            {canQuote ? (
              <Button asChild>
                <Link href={quotationHref(run, top?.product_id)}>
                  <FileText aria-hidden />
                  Start quotation
                </Link>
              </Button>
            ) : null}
            {run.actions.includes("view_lead") && run.lead_id ? (
              <Button asChild variant="outline">
                <Link href={`/app/leads/${run.lead_id}`}>
                  <Users aria-hidden />
                  Open lead {run.lead_number}
                </Link>
              </Button>
            ) : null}
            <Button asChild variant="outline">
              <Link href={`/app/recommend/${run.category}`}>
                <RotateCcw aria-hidden />
                Try different answers
              </Link>
            </Button>
          </div>
        }
      />
      {isCustomer && run.quote_requested_at ? (
        <p role="status" className="mb-4 rounded-md border bg-secondary/40 px-3 py-2 text-sm">
          Thanks, our sales team has your request and will call you to arrange a site survey.
        </p>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="space-y-4">
          {run.recommendations.length > 0 ? (
            <section aria-labelledby="matches-heading" className="space-y-4">
              <div>
                <h2 id="matches-heading" className="text-sm font-semibold">
                  {run.recommendations.length === 1
                    ? "The product that fits"
                    : `Best matches (${run.recommendations.length})`}
                </h2>
                <p className="mt-1 text-xs text-muted-foreground">{run.score_note}</p>
              </div>
              {comparedProducts.length >= 2 ? (
                <ComparisonTable products={comparedProducts} onClear={() => setCompared([])} />
              ) : run.recommendations.length >= 2 ? (
                <p className="text-xs text-muted-foreground">
                  Tick &ldquo;Compare&rdquo; on two or three products to see them side by side.
                </p>
              ) : null}
              {run.recommendations.map((rec) => (
                <RecommendationCard
                  key={rec.product_id}
                  rec={rec}
                  quoteHref={canQuote ? quotationHref(run, rec.product_id) : null}
                  productHref={isCustomer ? null : `/app/products/${rec.product_id}`}
                  compared={compared.includes(rec.product_id)}
                  onCompare={
                    run.recommendations.length >= 2
                      ? () => setCompared((c) => toggleCompare(c, rec.product_id))
                      : null
                  }
                />
              ))}
            </section>
          ) : (
            <section aria-labelledby="nomatch-heading" className="rounded-lg border bg-card p-5">
              <h2 id="nomatch-heading" className="font-semibold">
                No exact match in our catalogue
              </h2>
              <p className="mt-1 text-sm text-muted-foreground">
                {isCustomer
                  ? "Request a quote and our team will design a system for you. These came closest:"
                  : "These came closest, and this is what ruled them out:"}
              </p>
              <ExcludedList items={run.nearest} />
            </section>
          )}

          {run.excluded.length > 0 && run.recommendations.length > 0 ? (
            <details className="rounded-lg border bg-card p-5">
              <summary className="cursor-pointer text-sm font-semibold">
                Not suitable ({run.excluded.length}) and why
              </summary>
              <ExcludedList items={run.excluded} />
            </details>
          ) : null}
        </div>

        <aside className="space-y-6">
          <section aria-labelledby="need-heading" className="rounded-lg border bg-card p-5">
            <h2 id="need-heading" className="text-sm font-semibold">
              What you need
            </h2>
            <dl className="mt-3 space-y-3 text-sm">
              {run.derived.map((d) => (
                <div key={d.key}>
                  <dt className="text-muted-foreground">{d.label}</dt>
                  <dd className="font-medium">
                    {d.text}
                    {d.note ? (
                      <span className="block text-xs font-normal text-muted-foreground">
                        {d.note}
                      </span>
                    ) : null}
                  </dd>
                </div>
              ))}
            </dl>
          </section>
          {answers.length > 0 ? (
            <section aria-labelledby="answers-heading" className="rounded-lg border bg-card p-5">
              <h2 id="answers-heading" className="text-sm font-semibold">
                {isCustomer ? "Your answers" : "Answers"}
              </h2>
              <dl className="mt-3 space-y-2 text-sm">
                {answers.map((a) => (
                  <div key={a.label} className="flex justify-between gap-3">
                    <dt className="text-muted-foreground">{a.label}</dt>
                    <dd className="text-right">{a.value}</dd>
                  </div>
                ))}
              </dl>
            </section>
          ) : null}
          <section
            aria-labelledby="assumptions-heading"
            className="rounded-lg border bg-card p-5 text-sm"
          >
            <h2 id="assumptions-heading" className="text-sm font-semibold">
              How we worked it out
            </h2>
            <ul className="mt-2 list-disc space-y-1 pl-5 text-muted-foreground">
              {run.assumptions.map((a) => (
                <li key={a}>{a}</li>
              ))}
              <li>
                Scores come from fixed, published rules (not a trained model). Prices are
                indicative.
              </li>
            </ul>
            {run.weights.length > 0 ? (
              <>
                <h3 className="mt-4 text-sm font-semibold">How the score is weighted</h3>
                <ul className="mt-2 space-y-1">
                  {run.weights.map((w) => (
                    <li key={w.key} className="flex justify-between gap-3">
                      <span className="text-muted-foreground">{w.label}</span>
                      <span className="tabular-nums">{weightPercent(w.weight)}%</span>
                    </li>
                  ))}
                </ul>
                <p className="mt-2 text-xs text-muted-foreground">
                  {run.config_source === "organisation"
                    ? "This business has set its own weights."
                    : "Default weights from the published rules."}
                </p>
              </>
            ) : null}
            <p className="mt-3 text-xs text-muted-foreground">
              Rules {run.ruleset_version} · engine {run.engine_version}
            </p>
          </section>
        </aside>
      </div>

      {asking ? (
        <QuoteDialog
          runId={run.id}
          onClose={() => setAsking(false)}
          onDone={() => {
            setAsking(false);
            onChanged();
          }}
        />
      ) : null}
    </>
  );
}

function RecommendationCard({
  rec,
  quoteHref,
  productHref,
  compared,
  onCompare,
}: {
  rec: RecommendedProduct;
  quoteHref: string | null;
  productHref: string | null;
  compared: boolean;
  onCompare: (() => void) | null;
}) {
  const score = scorePercent(rec.total_score);
  const hasInstallation = Number(rec.installation_charge) > 0;
  const compareId = `compare-${rec.product_id}`;
  return (
    <article aria-labelledby={`rec-${rec.product_id}`} className="rounded-lg border bg-card p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <Badge variant={rec.rank === 1 ? "info" : "neutral"}>
            {rec.rank === 1 ? "Best match" : `#${rec.rank}`}
          </Badge>
          <h3 id={`rec-${rec.product_id}`} className="font-semibold">
            {productHref ? (
              <Link href={productHref} className="hover:text-primary hover:underline">
                {rec.name}
              </Link>
            ) : (
              rec.name
            )}
          </h3>
          <p className="font-mono text-xs text-muted-foreground">{rec.sku}</p>
        </div>
        <div className="text-right">
          <p className="text-lg font-semibold tabular-nums">{formatMoney(rec.installed_price)}</p>
          <p className="text-xs text-muted-foreground">
            {hasInstallation
              ? `${formatMoney(rec.price)} + ${formatMoney(rec.installation_charge)} installation`
              : "indicative price"}
          </p>
          <p className="mt-1 text-xs font-medium">
            {availabilityText(rec.availability, rec.available_units)}
          </p>
        </div>
      </div>

      <div className="mt-4">
        <div className="flex items-center justify-between text-xs">
          <span className="font-medium">Match score</span>
          <span className="tabular-nums">{score}/100</span>
        </div>
        <div
          className="mt-1 h-2 overflow-hidden rounded-full bg-secondary"
          role="meter"
          aria-label="Match score"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={score}
        >
          <div className="h-full rounded-full bg-primary" style={{ width: `${score}%` }} />
        </div>
      </div>
      <p className="mt-3 text-sm">{rec.headline}</p>
      {rec.attributes.length > 0 ? (
        <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1 text-xs sm:grid-cols-3">
          {rec.attributes.map((a) => (
            <div key={a.key}>
              <dt className="text-muted-foreground">{a.label}</dt>
              <dd className="font-medium">{a.value}</dd>
            </div>
          ))}
        </dl>
      ) : null}

      {rec.warnings.length > 0 ? (
        <ul className="mt-3 space-y-1 text-sm">
          {rec.warnings.map((w) => (
            <li key={w} className="flex items-start gap-2">
              <TriangleAlert aria-hidden className="mt-0.5 size-4 shrink-0 text-warning" />
              <span>{w}</span>
            </li>
          ))}
        </ul>
      ) : null}

      <details className="mt-4">
        <summary className="cursor-pointer text-sm font-medium text-primary">
          Why this score
        </summary>
        <table className="mt-3 w-full text-sm">
          <caption className="sr-only">Score breakdown for {rec.name}</caption>
          <thead>
            <tr className="text-left text-xs text-muted-foreground">
              <th scope="col" className="pb-2 font-medium">
                Factor
              </th>
              <th scope="col" className="pb-2 font-medium">
                Why
              </th>
              <th scope="col" className="pb-2 text-right font-medium">
                Points
              </th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {rec.factors.map((f) => (
              <tr key={f.key}>
                <th scope="row" className="py-2 pr-3 text-left font-medium whitespace-nowrap">
                  {f.label}
                  <span className="block text-xs font-normal text-muted-foreground">
                    up to {weightPercent(f.weight)}
                  </span>
                </th>
                <td className="py-2 pr-3">{f.sentence}</td>
                <td className="py-2 text-right tabular-nums">{factorPoints(f)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>

      {quoteHref || onCompare ? (
        <div className="mt-4 flex flex-wrap items-center gap-4">
          {quoteHref ? (
            <Button asChild size="sm" variant="outline">
              <Link href={quoteHref}>Quote this product</Link>
            </Button>
          ) : null}
          {onCompare ? (
            <span className="flex items-center gap-2 text-sm">
              <Checkbox id={compareId} checked={compared} onChange={onCompare} />
              <Label htmlFor={compareId} className="font-normal">
                Compare
              </Label>
            </span>
          ) : null}
        </div>
      ) : null}
    </article>
  );
}

function ComparisonTable({
  products,
  onClear,
}: {
  products: RecommendedProduct[];
  onClear: () => void;
}) {
  const rows = comparisonRows(products, (amount) => formatMoney(amount));
  return (
    <section aria-labelledby="compare-heading" className="rounded-lg border bg-card p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 id="compare-heading" className="text-sm font-semibold">
          Side by side ({products.length} of up to {MAX_COMPARE})
        </h3>
        <Button size="sm" variant="ghost" onClick={onClear}>
          Clear
        </Button>
      </div>
      <div className="mt-3 overflow-x-auto">
        <table className="w-full min-w-[480px] text-sm">
          <caption className="sr-only">
            Comparison of the selected products; differences are highlighted
          </caption>
          <thead>
            <tr className="border-b text-left">
              <th scope="col" className="py-2 pr-3 text-xs font-medium text-muted-foreground">
                &nbsp;
              </th>
              {products.map((p) => (
                <th key={p.product_id} scope="col" className="py-2 pr-3 font-semibold">
                  {p.name}
                  <span className="block font-mono text-xs font-normal text-muted-foreground">
                    #{p.rank}
                  </span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y">
            {rows.map((r) => (
              <tr key={r.key} className={r.differs ? "bg-secondary/40" : undefined}>
                <th
                  scope="row"
                  className="py-2 pr-3 text-left text-xs font-medium text-muted-foreground"
                >
                  {r.label}
                </th>
                {r.values.map((v, i) => (
                  <td key={products[i]?.product_id ?? i} className="py-2 pr-3 tabular-nums">
                    {v}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-2 text-xs text-muted-foreground">
        Shaded rows differ. Factor rows show points out of 100; the match score is a ranking score,
        not a probability.
      </p>
    </section>
  );
}

function ExcludedList({ items }: { items: ExcludedProduct[] }) {
  return (
    <ul className="mt-3 divide-y text-sm">
      {items.map((e) => (
        <li key={e.product_id} className="py-2">
          <p className="flex flex-wrap justify-between gap-2">
            <span className="font-medium">{e.name}</span>
            <span className="text-muted-foreground tabular-nums">
              {formatMoney(e.installed_price)}
              {e.availability === "out_of_stock" ? " · out of stock" : ""}
            </span>
          </p>
          <ul className="mt-1 list-disc pl-5 text-muted-foreground">
            {e.reasons.map((reason) => (
              <li key={reason}>{reason}</li>
            ))}
          </ul>
        </li>
      ))}
    </ul>
  );
}

function QuoteDialog({
  runId,
  onClose,
  onDone,
}: {
  runId: string;
  onClose: () => void;
  onDone: () => void;
}) {
  const toast = useToast();
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | undefined>(undefined);
  const [saving, setSaving] = useState(false);
  const submit = async () => {
    setSaving(true);
    setError(undefined);
    try {
      await recommendationsApi.requestQuote(runId, notes.trim() || null);
      toast.success("Request sent", "Our sales team will call you to arrange a site survey.");
      onDone();
    } catch (e) {
      setSaving(false);
      setError(e instanceof Error ? e.message : "The request could not be sent.");
    }
  };
  return (
    <Dialog
      open
      onOpenChange={(open) => (open ? undefined : onClose())}
      title="Request a quote"
      description="We will call you, check the site and send a detailed quotation. There is no obligation."
      footer={
        <>
          <Button variant="outline" onClick={onClose}>
            Not now
          </Button>
          <Button disabled={saving} onClick={submit}>
            {saving ? "Sending…" : "Send request"}
          </Button>
        </>
      }
    >
      <FormField
        label="Anything we should know?"
        error={error}
        hint="For example, the best time to call."
      >
        {(control) => (
          <Textarea
            {...control}
            rows={3}
            maxLength={1000}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
          />
        )}
      </FormField>
    </Dialog>
  );
}
