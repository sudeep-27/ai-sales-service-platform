"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  CircleCheck,
  Copy,
  FileText,
  Pencil,
  Printer,
  Send,
  ShieldCheck,
  Undo2,
  CircleX,
} from "lucide-react";

import { PageHeader } from "@/components/app/page-header";
import { StatusBadge } from "@/components/domain/status-badge";
import { AccessDenied, EmptyState, ErrorState } from "@/components/feedback/states";
import { useToast } from "@/components/feedback/toaster";
import { FormField } from "@/components/forms/form-field";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { can } from "@/features/session/roles";
import { useSession } from "@/features/session/session-provider";
import { ApiError } from "@/lib/api/errors";
import { formatDate, formatDateTime, formatMoney } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

import { quotationsApi, type QuotationAction, type QuotationDetail } from "../api";
import { trimDecimal } from "../form-model";
import { displayStatus, quotationLabel } from "../query";

const EXACT = { exact: true } as const;

const crumbs = (last: string) => [
  { label: "Dashboard", href: "/app" },
  { label: "Quotations", href: "/app/quotations" },
  { label: last },
];

export function QuotationDetailPage({ id }: { id: string }) {
  const { user } = useSession();
  const quotation = useAsync(() => quotationsApi.get(id), [id]);
  if (!can(user, "quotation:read")) {
    return (
      <>
        <PageHeader title="Quotation" breadcrumbs={crumbs("Quotation")} />
        <AccessDenied description="Quotations are available to admins, sales executives and customers." />
      </>
    );
  }
  if (quotation.status === "error" && !quotation.data) {
    const notFound = quotation.error instanceof ApiError && quotation.error.status === 404;
    return (
      <>
        <PageHeader
          title={notFound ? "Quotation not found" : "Quotation"}
          breadcrumbs={crumbs("Quotation")}
        />
        {notFound ? (
          <EmptyState
            title="This quotation is not available"
            description="It does not exist, has not been sent to you yet, or belongs to someone else."
            action={
              <Button asChild variant="outline" size="sm">
                <Link href="/app/quotations">Back to quotations</Link>
              </Button>
            }
          />
        ) : (
          <ErrorState description={quotation.error?.message} onRetry={quotation.reload} />
        )}
      </>
    );
  }
  if (!quotation.data) {
    return (
      <div className="space-y-4" aria-busy="true" aria-label="Loading quotation">
        <Skeleton className="h-10 w-72" />
        <Skeleton className="h-64" />
      </div>
    );
  }
  return <QuotationView quotation={quotation.data} onChanged={quotation.reload} />;
}

type DialogKind = "send" | "accept" | "reject" | null;

function QuotationView({
  quotation: q,
  onChanged,
}: {
  quotation: QuotationDetail;
  onChanged: () => void;
}) {
  const { user } = useSession();
  const router = useRouter();
  const toast = useToast();
  const [busy, setBusy] = useState<QuotationAction | null>(null);
  const [dialog, setDialog] = useState<DialogKind>(null);
  const isCustomer = user.role === "customer";
  const has = (action: QuotationAction) => q.actions.includes(action);
  const label = quotationLabel(q.quotation_number, q.revision);
  const shownStatus = displayStatus(q.status, q.is_expired);
  const latest = q.revisions.at(-1);

  const run = async (
    action: QuotationAction,
    call: () => Promise<unknown>,
    success: string,
    detail?: string,
  ) => {
    setBusy(action);
    try {
      const result = await call();
      toast.success(success, detail);
      setDialog(null);
      if (action === "revise" && result && typeof result === "object" && "id" in result) {
        router.push(`/app/quotations/${String(result.id)}/edit`);
        return;
      }
      if (action === "accept" && result && typeof result === "object" && "id" in result) {
        router.push(`/app/orders/${String(result.id)}`);
        return;
      }
      onChanged();
    } catch (error) {
      toast.error("That did not work", actionErrorMessage(error));
      onChanged(); // show the current state; someone may have changed it meanwhile
    } finally {
      setBusy(null);
    }
  };

  return (
    <>
      <PageHeader
        title={label}
        breadcrumbs={crumbs(label)}
        meta={<StatusBadge status={shownStatus} />}
        description={`${q.customer.full_name} · created ${formatDate(q.created_at)}${
          q.created_by_name && !isCustomer ? ` by ${q.created_by_name}` : ""
        }`}
        actions={
          <>
            <Button variant="outline" asChild>
              <Link href={`/app/quotations/${q.id}/print`}>
                <Printer aria-hidden />
                Print / PDF
              </Link>
            </Button>
            {has("edit") ? (
              <Button variant="outline" asChild>
                <Link href={`/app/quotations/${q.id}/edit`}>
                  <Pencil aria-hidden />
                  Edit
                </Link>
              </Button>
            ) : null}
            {has("return_to_draft") ? (
              <Button
                variant="ghost"
                disabled={busy !== null}
                onClick={() =>
                  run(
                    "return_to_draft",
                    () => quotationsApi.returnToDraft(q.id),
                    "Moved back to draft",
                    q.status === "approved" ? "Changes will need approval again." : undefined,
                  )
                }
              >
                <Undo2 aria-hidden />
                {q.status === "pending_approval" ? "Withdraw approval request" : "Back to draft"}
              </Button>
            ) : null}
            {has("revise") ? (
              <Button
                variant="outline"
                disabled={busy !== null}
                onClick={() =>
                  run(
                    "revise",
                    () => quotationsApi.revise(q.id),
                    "Revision created",
                    "It is priced from today's catalogue. The customer keeps the current version until you send it.",
                  )
                }
              >
                <Copy aria-hidden />
                Create revision
              </Button>
            ) : null}
            {has("submit_approval") ? (
              <Button
                disabled={busy !== null}
                onClick={() =>
                  run(
                    "submit_approval",
                    () => quotationsApi.submitForApproval(q.id),
                    "Sent for approval",
                    "Admins have been notified.",
                  )
                }
              >
                <ShieldCheck aria-hidden />
                Submit for approval
              </Button>
            ) : null}
            {has("approve") ? (
              <Button
                disabled={busy !== null}
                onClick={() =>
                  run("approve", () => quotationsApi.approve(q.id), "Discount approved")
                }
              >
                <ShieldCheck aria-hidden />
                Approve discount
              </Button>
            ) : null}
            {has("send") ? (
              <Button disabled={busy !== null} onClick={() => setDialog("send")}>
                <Send aria-hidden />
                Send to customer
              </Button>
            ) : null}
            {has("reject") ? (
              <Button
                variant="outline"
                disabled={busy !== null}
                onClick={() => setDialog("reject")}
              >
                <CircleX aria-hidden />
                {isCustomer ? "Decline" : "Record rejection"}
              </Button>
            ) : null}
            {has("accept") ? (
              <Button disabled={busy !== null} onClick={() => setDialog("accept")}>
                <CircleCheck aria-hidden />
                {isCustomer ? "Accept quotation" : "Record acceptance"}
              </Button>
            ) : null}
          </>
        }
      />

      <StatusNotice quotation={q} isCustomer={isCustomer} latestId={latest?.id ?? q.id} />

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="space-y-6">
          <section aria-labelledby="lines-heading" className="rounded-lg border bg-card">
            <h2 id="lines-heading" className="border-b px-5 py-3 text-sm font-semibold">
              Products and prices
            </h2>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[44rem] text-sm">
                <caption className="sr-only">Quotation lines</caption>
                <thead>
                  <tr className="border-b text-left text-xs text-muted-foreground">
                    <th scope="col" className="px-5 py-2 font-medium">
                      Product
                    </th>
                    <th scope="col" className="py-2 pr-3 text-right font-medium">
                      Qty
                    </th>
                    <th scope="col" className="py-2 pr-3 text-right font-medium">
                      Unit price
                    </th>
                    <th scope="col" className="py-2 pr-3 text-right font-medium">
                      Discount
                    </th>
                    <th scope="col" className="py-2 pr-3 text-right font-medium">
                      Tax
                    </th>
                    <th scope="col" className="py-2 pr-5 text-right font-medium">
                      Amount
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {q.items.map((item) => (
                    <tr key={item.line_no} className="border-b align-top last:border-b-0">
                      <td className="px-5 py-2">
                        <p className="font-medium">{item.description_snapshot}</p>
                        <p className="font-mono text-xs text-muted-foreground">
                          {item.sku_snapshot}
                        </p>
                      </td>
                      <td className="tabular py-2 pr-3 text-right">{trimDecimal(item.quantity)}</td>
                      <td className="tabular py-2 pr-3 text-right">
                        {formatMoney(item.unit_price, EXACT)}
                      </td>
                      <td className="tabular py-2 pr-3 text-right">
                        {item.discount_amount === "0.00" ? (
                          "—"
                        ) : (
                          <>
                            −{formatMoney(item.discount_amount, EXACT)}
                            <span className="block text-xs text-muted-foreground">
                              {trimDecimal(item.discount_percent)}%
                            </span>
                          </>
                        )}
                      </td>
                      <td className="tabular py-2 pr-3 text-right">
                        {formatMoney(item.tax_amount, EXACT)}
                        <span className="block text-xs text-muted-foreground">
                          {trimDecimal(item.tax_rate)}%
                        </span>
                      </td>
                      <td className="tabular py-2 pr-5 text-right font-medium">
                        {formatMoney(item.line_total, EXACT)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <dl className="ml-auto max-w-xs space-y-1.5 border-t px-5 py-4 text-sm">
              <Row label="Subtotal" value={formatMoney(q.subtotal, EXACT)} />
              {q.discount_total !== "0.00" ? (
                <Row label="Discount" value={`−${formatMoney(q.discount_total, EXACT)}`} />
              ) : null}
              <Row label="Tax (GST)" value={formatMoney(q.tax_total, EXACT)} />
              <div className="flex justify-between border-t pt-2 text-base font-semibold">
                <dt>Total</dt>
                <dd className="tabular">{formatMoney(q.grand_total, EXACT)}</dd>
              </div>
            </dl>
          </section>

          {q.notes ? (
            <section aria-labelledby="notes-heading" className="rounded-lg border bg-card p-5">
              <h2 id="notes-heading" className="text-sm font-semibold">
                Notes
              </h2>
              <p className="mt-2 text-sm whitespace-pre-line">{q.notes}</p>
            </section>
          ) : null}
        </div>

        <aside className="space-y-6">
          <section
            aria-labelledby="customer-heading"
            className="rounded-lg border bg-card p-5 text-sm"
          >
            <h2 id="customer-heading" className="text-sm font-semibold">
              Customer
            </h2>
            <p className="mt-2 font-medium">{q.customer.full_name}</p>
            {q.customer.company_name ? <p>{q.customer.company_name}</p> : null}
            {q.customer.phone ? <p className="font-mono text-xs">{q.customer.phone}</p> : null}
            {q.customer.email ? <p className="text-xs break-all">{q.customer.email}</p> : null}
            {q.customer.gstin ? (
              <p className="text-xs text-muted-foreground">GSTIN {q.customer.gstin}</p>
            ) : null}
          </section>

          <section aria-labelledby="facts-heading" className="rounded-lg border bg-card p-5">
            <h2 id="facts-heading" className="text-sm font-semibold">
              Details
            </h2>
            <dl className="mt-3 space-y-2 text-sm">
              <Fact label="Valid until">
                {formatDate(q.valid_until)}
                {q.is_expired ? <span className="text-danger"> (expired)</span> : null}
              </Fact>
              <Fact label="Sent">{formatDateTime(q.sent_at)}</Fact>
              {q.decided_at ? <Fact label="Decided">{formatDateTime(q.decided_at)}</Fact> : null}
              {!isCustomer && q.lead_id ? (
                <Fact label="Lead">
                  <Link
                    href={`/app/leads/${q.lead_id}`}
                    className="font-mono hover:text-primary hover:underline"
                  >
                    {q.lead_number ?? "Open lead"}
                  </Link>
                </Fact>
              ) : null}
              {q.recommendation_run_id ? (
                <Fact label="Prepared from">
                  <Link
                    href={`/app/recommend/runs/${q.recommendation_run_id}`}
                    className="hover:text-primary hover:underline"
                  >
                    a recommendation
                  </Link>
                </Fact>
              ) : null}
              {!isCustomer && q.approved_by_name ? (
                <Fact label="Discount approved">
                  {q.approved_by_name}, {formatDateTime(q.approved_at)}
                </Fact>
              ) : null}
              {q.order_id ? (
                <Fact label="Order">
                  <Link
                    href={`/app/orders/${q.order_id}`}
                    className="font-mono hover:text-primary hover:underline"
                  >
                    {q.order_number}
                  </Link>
                </Fact>
              ) : null}
            </dl>
          </section>

          {q.revisions.length > 1 ? (
            <section aria-labelledby="revisions-heading" className="rounded-lg border bg-card p-5">
              <h2 id="revisions-heading" className="flex items-center gap-2 text-sm font-semibold">
                <FileText aria-hidden className="size-4 text-muted-foreground" />
                Revisions
              </h2>
              <ol className="mt-3 space-y-2 text-sm">
                {q.revisions.map((r) => (
                  <li key={r.id} className="flex items-center justify-between gap-2">
                    {r.id === q.id ? (
                      <span className="font-medium">Revision {r.revision} (this one)</span>
                    ) : (
                      <Link
                        href={`/app/quotations/${r.id}`}
                        className="hover:text-primary hover:underline"
                      >
                        Revision {r.revision}
                      </Link>
                    )}
                    <span className="flex items-center gap-2">
                      <span className="tabular text-xs">{formatMoney(r.grand_total, EXACT)}</span>
                      <StatusBadge status={displayStatus(r.status, r.is_expired)} />
                    </span>
                  </li>
                ))}
              </ol>
            </section>
          ) : null}
        </aside>
      </div>

      <Dialog
        open={dialog === "send"}
        onOpenChange={(open) => setDialog(open ? "send" : null)}
        title={`Send ${label}?`}
        description="After sending, prices and lines are locked. Changes need a new revision."
        footer={
          <>
            <Button variant="outline" onClick={() => setDialog(null)}>
              Cancel
            </Button>
            <Button
              disabled={busy !== null}
              onClick={() =>
                run(
                  "send",
                  () => quotationsApi.send(q.id),
                  "Quotation sent",
                  q.customer.email ? `An email to ${q.customer.email} is queued.` : undefined,
                )
              }
            >
              {busy === "send" ? "Sending…" : "Send"}
            </Button>
          </>
        }
      >
        <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
          <li>
            {q.customer.full_name} can see it in their account
            {q.customer.email ? " and is emailed a link" : ""}.
          </li>
          <li>It is valid until {formatDate(q.valid_until)}.</li>
          {q.revision > 1 ? (
            <li>The earlier revision is replaced and can no longer be accepted.</li>
          ) : null}
        </ul>
      </Dialog>

      <Dialog
        open={dialog === "accept"}
        onOpenChange={(open) => setDialog(open ? "accept" : null)}
        title={isCustomer ? "Accept this quotation?" : "Record the customer's acceptance?"}
        description={`Total ${formatMoney(q.grand_total, EXACT)} including tax. An order is created and stock is reserved.`}
        footer={
          <>
            <Button variant="outline" onClick={() => setDialog(null)}>
              Cancel
            </Button>
            <Button
              disabled={busy !== null}
              onClick={() =>
                run(
                  "accept",
                  () => quotationsApi.accept(q.id),
                  "Quotation accepted",
                  "The order has been created. Opening it now.",
                )
              }
            >
              {busy === "accept" ? "Accepting…" : "Accept"}
            </Button>
          </>
        }
      >
        {!isCustomer ? (
          <p className="text-sm text-muted-foreground">
            Only do this when the customer has confirmed, for example by phone or in writing.
          </p>
        ) : null}
      </Dialog>

      <RejectDialog
        open={dialog === "reject"}
        isCustomer={isCustomer}
        busy={busy === "reject"}
        onOpenChange={(open) => setDialog(open ? "reject" : null)}
        onConfirm={(reason) =>
          run(
            "reject",
            () => quotationsApi.reject(q.id, reason),
            isCustomer ? "Quotation declined" : "Rejection recorded",
          )
        }
      />
    </>
  );
}

function StatusNotice({
  quotation: q,
  isCustomer,
  latestId,
}: {
  quotation: QuotationDetail;
  isCustomer: boolean;
  latestId: string;
}) {
  let tone = "border-info/30 bg-info-subtle";
  let text: React.ReactNode = null;
  if (q.is_expired) {
    tone = "border-warning/30 bg-warning-subtle";
    text = isCustomer
      ? `This quotation expired on ${formatDate(q.valid_until)}. Please contact us for an updated quotation.`
      : `This quotation expired on ${formatDate(q.valid_until)}. Create a revision to send updated prices.`;
  } else if (q.status === "pending_approval") {
    tone = "border-warning/30 bg-warning-subtle";
    text = `Waiting for an admin to approve a discount above ${trimDecimal(q.discount_limit_percent)}%.`;
  } else if (q.status === "draft" && q.discount_requires_approval) {
    tone = "border-warning/30 bg-warning-subtle";
    text = `A discount is above ${trimDecimal(q.discount_limit_percent)}%: submit it for approval before sending.`;
  } else if (q.status === "rejected") {
    tone = "border-danger/30 bg-danger-subtle";
    text = `Declined${q.rejected_reason ? `: ${q.rejected_reason}` : "."}`;
  } else if (q.status === "superseded") {
    text = (
      <>
        A newer revision replaced this one.{" "}
        {latestId !== q.id ? (
          <Link href={`/app/quotations/${latestId}`} className="font-medium underline">
            Open the latest revision
          </Link>
        ) : null}
      </>
    );
  } else if (q.status === "converted") {
    tone = "border-success/30 bg-success-subtle";
    text = `Accepted on ${formatDate(q.decided_at)}${q.order_number ? `: order ${q.order_number} was created.` : "."}`;
  }
  if (!text) return null;
  return <div className={`mb-6 rounded-lg border px-4 py-3 text-sm ${tone}`}>{text}</div>;
}

function RejectDialog({
  open,
  isCustomer,
  busy,
  onOpenChange,
  onConfirm,
}: {
  open: boolean;
  isCustomer: boolean;
  busy: boolean;
  onOpenChange: (open: boolean) => void;
  onConfirm: (reason: string) => void;
}) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | undefined>(undefined);
  const submit = () => {
    const trimmed = reason.trim();
    if (trimmed.length < 3) {
      setError("Please give a short reason (at least 3 characters).");
      return;
    }
    setError(undefined);
    onConfirm(trimmed);
  };
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={isCustomer ? "Decline this quotation?" : "Record the customer's rejection?"}
      description="The reason helps us prepare a better offer."
      footer={
        <>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button variant="destructive" disabled={busy} onClick={submit}>
            {busy ? "Saving…" : isCustomer ? "Decline" : "Record rejection"}
          </Button>
        </>
      }
    >
      <FormField
        label="Reason"
        required
        error={error}
        hint="For example: over budget, chose another brand."
      >
        {(control) => (
          <Textarea
            {...control}
            rows={3}
            maxLength={500}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
          />
        )}
      </FormField>
    </Dialog>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="tabular">{value}</dd>
    </div>
  );
}

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-3">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="text-right">{children}</dd>
    </div>
  );
}

export function actionErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    switch (error.code) {
      case "QUOTE_EXPIRED":
        return "This quotation has expired. A revision with a new validity date is needed.";
      case "APPROVAL_REQUIRED":
        return "The discount must be approved by an admin first.";
      case "REVISION_IN_PROGRESS":
        return "A revision is already being prepared. Open it from the revisions list.";
      case "INVALID_STATE":
        return "This quotation has changed in the meantime. The page now shows its current state.";
      case "PERMISSION_DENIED":
        return "Your role cannot do this.";
      default:
        return error.message;
    }
  }
  return error instanceof Error ? error.message : "Please try again.";
}
