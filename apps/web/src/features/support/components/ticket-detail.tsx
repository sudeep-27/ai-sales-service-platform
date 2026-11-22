"use client";

import { useState } from "react";
import Link from "next/link";
import {
  Ban,
  CalendarPlus,
  CircleCheck,
  Pause,
  Pencil,
  Phone,
  Play,
  RotateCcw,
  Search,
  UserPlus,
  Wrench,
} from "lucide-react";

import { PageHeader } from "@/components/app/page-header";
import { StatusBadge } from "@/components/domain/status-badge";
import { EmptyState, ErrorState } from "@/components/feedback/states";
import { useToast } from "@/components/feedback/toaster";
import { FormField } from "@/components/forms/form-field";
import { ReasonDialog } from "@/components/forms/reason-dialog";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Checkbox, Input, Label, Select, Textarea } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { searchProducts } from "@/features/catalog/api";
import { visitsApi } from "@/features/fieldservice/api";
import { ScheduleDialog } from "@/features/fieldservice/components/schedule-dialog";
import { JobFeedbackCard } from "@/features/feedback/components/feedback-cards";
import { useSession } from "@/features/session/session-provider";
import { ApiError } from "@/lib/api/errors";
import type { ProductListItem } from "@/lib/api/types";
import { formatDate, formatDateTime, formatMoney, formatWindow } from "@/lib/format";
import { useAsync } from "@/lib/use-async";
import { useNow } from "@/lib/use-now";

import {
  ticketsApi,
  type TicketAction,
  type TicketCategory,
  type TicketDetail,
  type TicketPriority,
} from "../api";
import {
  CATEGORY_LABELS,
  PRIORITIES,
  PRIORITY_LABELS,
  WARRANTY_LABELS,
  confidenceText,
  describeEvent,
  slaBadge,
  slaText,
  triageSourceLabel,
} from "../query";
import { TechnicianBriefCard, TicketGuidanceCard } from "./ticket-guidance";

const EXACT = { exact: true } as const;

export function TicketDetailPage({ id }: { id: string }) {
  const ticket = useAsync(() => ticketsApi.get(id), [id]);
  const crumbs = [
    { label: "Dashboard", href: "/app" },
    { label: "Service tickets", href: "/app/tickets" },
    { label: ticket.data?.ticket_number ?? "Ticket" },
  ];
  if (ticket.status === "error" && !ticket.data) {
    const notFound =
      ticket.error instanceof ApiError &&
      (ticket.error.status === 404 || ticket.error.status === 403);
    return (
      <>
        <PageHeader title={notFound ? "Ticket not found" : "Ticket"} breadcrumbs={crumbs} />
        {notFound ? (
          <EmptyState
            title="This ticket is not available"
            description="It does not exist, or it is not yours to see."
            action={
              <Button asChild variant="outline" size="sm">
                <Link href="/app/tickets">Back to tickets</Link>
              </Button>
            }
          />
        ) : (
          <ErrorState description={ticket.error?.message} onRetry={ticket.reload} />
        )}
      </>
    );
  }
  if (!ticket.data) {
    return (
      <div className="space-y-4" aria-busy="true" aria-label="Loading ticket">
        <Skeleton className="h-10 w-72" />
        <Skeleton className="h-64" />
      </div>
    );
  }
  return <TicketView ticket={ticket.data} crumbs={crumbs} onChanged={ticket.reload} />;
}

type DialogName =
  "assign" | "hold" | "resolve" | "reopen" | "close_unresolved" | "part" | "edit" | "visit" | null;

function TicketView({
  ticket: t,
  crumbs,
  onChanged,
}: {
  ticket: TicketDetail;
  crumbs: { label: string; href?: string }[];
  onChanged: () => void;
}) {
  const { user } = useSession();
  const toast = useToast();
  const now = useNow();
  const isCustomer = user.role === "customer";
  const isTechnician = user.role === "technician";
  const has = (action: TicketAction) => t.actions.includes(action);
  const [dialog, setDialog] = useState<DialogName>(null);
  const [busy, setBusy] = useState(false);

  const run = async (action: () => Promise<TicketDetail>, done: string, detail?: string) => {
    setBusy(true);
    try {
      await action();
      toast.success(done, detail);
    } catch (error) {
      toast.error("That did not work", error instanceof Error ? error.message : undefined);
    } finally {
      setBusy(false);
      onChanged();
    }
  };
  const closeDialog = (message?: string) => {
    setDialog(null);
    if (message) toast.success(message);
    onChanged();
  };

  return (
    <>
      <PageHeader
        title={t.subject}
        breadcrumbs={crumbs}
        meta={
          <span className="flex flex-wrap gap-2">
            <StatusBadge status={t.status} />
            {!isCustomer ? <StatusBadge status={t.priority} /> : null}
          </span>
        }
        description={`${t.ticket_number} · raised ${formatDateTime(t.created_at)}${t.created_by_name ? ` by ${t.created_by_name}` : ""}`}
        actions={
          <>
            {has("edit") ? (
              <Button variant="ghost" onClick={() => setDialog("edit")}>
                <Pencil aria-hidden />
                Priority / charge
              </Button>
            ) : null}
            {has("close_unresolved") ? (
              <Button variant="ghost" onClick={() => setDialog("close_unresolved")}>
                <Ban aria-hidden />
                Close without fix
              </Button>
            ) : null}
            {has("book_visit") ? (
              <Button variant="outline" onClick={() => setDialog("visit")}>
                <CalendarPlus aria-hidden />
                Book visit
              </Button>
            ) : null}
            {has("assign") ? (
              <Button
                variant={t.assigned_to ? "outline" : "default"}
                onClick={() => setDialog("assign")}
              >
                <UserPlus aria-hidden />
                {t.assigned_to ? "Reassign" : "Assign"}
              </Button>
            ) : null}
            {has("start") ? (
              <Button
                disabled={busy}
                onClick={() =>
                  run(() => ticketsApi.start(t.id), "Work started", "The customer has been told.")
                }
              >
                <Play aria-hidden />
                Start work
              </Button>
            ) : null}
            {has("hold") ? (
              <Button variant="outline" onClick={() => setDialog("hold")}>
                <Pause aria-hidden />
                Put on hold
              </Button>
            ) : null}
            {has("resume") ? (
              <Button
                disabled={busy}
                onClick={() => run(() => ticketsApi.resume(t.id), "Work resumed")}
              >
                <Play aria-hidden />
                Resume
              </Button>
            ) : null}
            {has("record_part") ? (
              <Button variant="outline" onClick={() => setDialog("part")}>
                <Wrench aria-hidden />
                Part used
              </Button>
            ) : null}
            {has("resolve") ? (
              <Button onClick={() => setDialog("resolve")}>
                <CircleCheck aria-hidden />
                Resolve
              </Button>
            ) : null}
            {has("reopen") ? (
              <Button variant="outline" onClick={() => setDialog("reopen")}>
                <RotateCcw aria-hidden />
                {isCustomer ? "Still not fixed" : "Reopen"}
              </Button>
            ) : null}
            {has("confirm") ? (
              <Button
                disabled={busy}
                onClick={() =>
                  run(() => ticketsApi.confirm(t.id), "Thank you!", "The ticket is closed.")
                }
              >
                <CircleCheck aria-hidden />
                Yes, it is fixed
              </Button>
            ) : null}
            {has("close") ? (
              <Button
                disabled={busy}
                onClick={() => run(() => ticketsApi.close(t.id, null), "Ticket closed")}
              >
                <CircleCheck aria-hidden />
                Close
              </Button>
            ) : null}
          </>
        }
      />

      <TicketNotice ticket={t} isCustomer={isCustomer} />

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="space-y-6">
          <section
            aria-labelledby="problem-heading"
            className="rounded-lg border bg-card p-5 text-sm"
          >
            <h2 id="problem-heading" className="text-sm font-semibold">
              {CATEGORY_LABELS[t.category]}
            </h2>
            <p className="mt-2 whitespace-pre-line">{t.description}</p>
          </section>

          <Timeline ticket={t} onChanged={onChanged} />

          {t.parts.length > 0 || has("record_part") ? (
            <section aria-labelledby="parts-heading" className="rounded-lg border bg-card">
              <h2 id="parts-heading" className="border-b px-5 py-3 text-sm font-semibold">
                Parts used
              </h2>
              {t.parts.length === 0 ? (
                <p className="px-5 py-4 text-sm text-muted-foreground">No parts used yet.</p>
              ) : (
                <ul className="divide-y">
                  {t.parts.map((p) => (
                    <li
                      key={p.id}
                      className="flex flex-wrap items-start justify-between gap-3 px-5 py-3 text-sm"
                    >
                      <div className="min-w-0">
                        <p className="font-medium">
                          {p.quantity} × {p.description}
                        </p>
                        <p className="font-mono text-xs text-muted-foreground">
                          {p.sku}
                          {p.recorded_by_name ? ` · ${p.recorded_by_name}` : ""} ·{" "}
                          {formatDate(p.created_at)}
                        </p>
                      </div>
                      <p className="text-right text-xs">
                        {p.chargeable ? "Chargeable" : "Covered"}
                        {p.unit_price !== null && p.chargeable ? (
                          <span className="tabular block">
                            {formatMoney(p.unit_price, EXACT)} each + tax
                          </span>
                        ) : null}
                      </p>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          ) : null}
        </div>

        <aside className="space-y-6">
          {!isCustomer && (t.triage || has("rerun_triage")) ? (
            <TriageCard
              ticket={t}
              busy={busy}
              onApply={() =>
                run(
                  () => ticketsApi.applyTriage(t.id, t.version),
                  "Suggestion applied",
                  "Category and priority updated.",
                )
              }
              onRerun={() => run(() => ticketsApi.rerunTriage(t.id), "Suggestion updated")}
            />
          ) : null}
          <JobFeedbackCard
            subjectType="ticket"
            subjectId={t.id}
            finished={t.status === "resolved" || t.status === "closed"}
          />
          <TicketGuidanceCard ticketId={t.id} refreshKey={t.version} />
          {!isCustomer ? <TechnicianBriefCard ticketId={t.id} refreshKey={t.version} /> : null}
          <section
            aria-labelledby="customer-heading"
            className="rounded-lg border bg-card p-5 text-sm"
          >
            <h2 id="customer-heading" className="text-sm font-semibold">
              {isCustomer ? "Your details" : "Customer"}
            </h2>
            <p className="mt-2 font-medium">{t.customer.full_name}</p>
            {t.customer.email ? <p className="text-xs break-all">{t.customer.email}</p> : null}
            {t.customer.phone && !isCustomer ? (
              <Button asChild variant="outline" size="sm" className="mt-3">
                <a href={`tel:${t.customer.phone}`}>
                  <Phone aria-hidden />
                  {t.customer.phone}
                </a>
              </Button>
            ) : null}
          </section>

          <section
            aria-labelledby="product-heading"
            className="rounded-lg border bg-card p-5 text-sm"
          >
            <h2 id="product-heading" className="text-sm font-semibold">
              Product
            </h2>
            {t.asset ? (
              <>
                {isTechnician ? (
                  <p className="mt-2 font-medium">{t.asset.product_name}</p>
                ) : (
                  <Link
                    href={`/app/assets/${t.asset.id}`}
                    className="mt-2 block font-medium hover:text-primary hover:underline"
                  >
                    {t.asset.product_name}
                  </Link>
                )}
                <p className="font-mono text-xs text-muted-foreground">
                  {t.asset.serial_numbers.length > 0
                    ? t.asset.serial_numbers.join(", ")
                    : t.asset.sku}
                </p>
                <p className="mt-2 text-xs whitespace-pre-line">{t.asset.site_address}</p>
                <p className="mt-2 text-xs text-muted-foreground">
                  Installed {formatDate(t.asset.installed_on)}
                  {t.asset.warranty_ends_on
                    ? ` · warranty until ${formatDate(t.asset.warranty_ends_on)}`
                    : ""}
                </p>
              </>
            ) : (
              <p className="mt-2 text-muted-foreground">Not linked to an installed product.</p>
            )}
            <div className="mt-3 flex flex-wrap gap-2">
              <StatusBadge
                status={t.warranty_status === "unknown" ? "warranty_unknown" : t.warranty_status}
              />
            </div>
            <p className="mt-2 text-xs text-muted-foreground">
              Checked when the ticket was raised: {WARRANTY_LABELS[t.warranty_status].toLowerCase()}
              .
            </p>
            {!isTechnician ? (
              <p className="mt-2 text-xs">
                {t.is_chargeable
                  ? t.charge_amount !== null
                    ? `Chargeable: ${formatMoney(t.charge_amount, EXACT)}`
                    : "Chargeable work (amount to be confirmed)"
                  : "No charge for this work"}
                {t.parts_value && t.parts_value !== "0.00"
                  ? ` · parts ${formatMoney(t.parts_value, EXACT)} + tax`
                  : ""}
              </p>
            ) : null}
          </section>

          {!isCustomer ? (
            <section
              aria-labelledby="sla-heading"
              className="rounded-lg border bg-card p-5 text-sm"
            >
              <h2 id="sla-heading" className="text-sm font-semibold">
                Service level
              </h2>
              <div className="mt-2 flex items-center gap-2">
                <StatusBadge status={slaBadge(t.sla_state)} />
                <span className="text-xs text-muted-foreground">
                  {slaText(t.sla_due_at, t.sla_state, now)}
                </span>
              </div>
              <dl className="mt-3 space-y-2">
                <Fact label="Resolve by">{formatDateTime(t.sla_due_at)}</Fact>
                <Fact label="First response">
                  {t.first_response_at ? formatDateTime(t.first_response_at) : "Not yet"}
                </Fact>
                <Fact label="Assigned to">{t.assignee_name ?? "Nobody yet"}</Fact>
                <Fact label="Raised via">{t.channel}</Fact>
              </dl>
            </section>
          ) : (
            <section
              aria-labelledby="who-heading"
              className="rounded-lg border bg-card p-5 text-sm"
            >
              <h2 id="who-heading" className="text-sm font-semibold">
                Looking after it
              </h2>
              <p className="mt-2">{t.assignee_name ?? "We will assign a technician shortly."}</p>
            </section>
          )}

          <section
            aria-labelledby="visits-heading"
            className="rounded-lg border bg-card p-5 text-sm"
          >
            <h2 id="visits-heading" className="text-sm font-semibold">
              Visits
            </h2>
            {t.visits.length === 0 ? (
              <p className="mt-2 text-muted-foreground">No visit booked.</p>
            ) : (
              <ul className="mt-2 space-y-3">
                {t.visits.map((v) => (
                  <li key={v.id} className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <Link
                        href={`/app/jobs/${v.id}`}
                        className="font-medium hover:text-primary hover:underline"
                      >
                        {formatWindow(v.scheduled_start, v.scheduled_end)}
                      </Link>
                      <p className="text-xs text-muted-foreground">
                        {v.appointment_number}
                        {v.technicians.length
                          ? ` · ${v.technicians.map((x) => x.full_name).join(", ")}`
                          : ""}
                      </p>
                    </div>
                    <StatusBadge status={v.status} />
                  </li>
                ))}
              </ul>
            )}
          </section>
        </aside>
      </div>

      {dialog === "assign" ? (
        <AssignDialog
          ticket={t}
          onClose={() => setDialog(null)}
          onDone={() => closeDialog("Technician assigned")}
        />
      ) : null}
      {dialog === "hold" ? (
        <ReasonDialog
          title="Put the ticket on hold"
          description="The customer sees the reason. The SLA clock keeps running."
          confirmLabel="Put on hold"
          keepLabel="Back"
          tone="default"
          hint="For example: waiting for a spare part, customer away until Monday."
          onClose={() => setDialog(null)}
          onConfirm={async (reason) => {
            await ticketsApi.hold(t.id, reason);
            closeDialog("Ticket on hold");
          }}
        />
      ) : null}
      {dialog === "resolve" ? (
        <ReasonDialog
          title="Resolve the ticket"
          description="The customer is asked to confirm the fix or reopen the ticket."
          confirmLabel="Resolve"
          keepLabel="Back"
          tone="default"
          fieldLabel="What was done"
          hint="For example: replaced the DC fuse and tested the inverter."
          onClose={() => setDialog(null)}
          onConfirm={async (notes) => {
            await ticketsApi.resolve(t.id, notes);
            closeDialog("Ticket resolved");
          }}
        />
      ) : null}
      {dialog === "reopen" ? (
        <ReasonDialog
          title={isCustomer ? "The problem is not fixed" : "Reopen the ticket"}
          description="It goes back to the technician."
          confirmLabel="Reopen"
          keepLabel="Back"
          tone="default"
          fieldLabel="What is still wrong"
          hint="For example: the error came back this evening."
          onClose={() => setDialog(null)}
          onConfirm={async (reason) => {
            await ticketsApi.reopen(t.id, reason);
            closeDialog("Ticket reopened");
          }}
        />
      ) : null}
      {dialog === "close_unresolved" ? (
        <ReasonDialog
          title="Close without a fix"
          description="Use this for duplicates or requests that were withdrawn. The customer is told."
          confirmLabel="Close ticket"
          hint="For example: duplicate of TK-2026-00012."
          onClose={() => setDialog(null)}
          onConfirm={async (notes) => {
            await ticketsApi.close(t.id, notes);
            closeDialog("Ticket closed");
          }}
        />
      ) : null}
      {dialog === "part" ? (
        <PartDialog
          ticket={t}
          onClose={() => setDialog(null)}
          onDone={() => closeDialog("Part recorded and taken out of stock")}
        />
      ) : null}
      {dialog === "edit" ? (
        <EditDialog
          ticket={t}
          onClose={() => setDialog(null)}
          onDone={() => closeDialog("Ticket updated")}
        />
      ) : null}
      {dialog === "visit" ? (
        <ScheduleDialog
          mode="book"
          title={`Book a service visit for ${t.ticket_number}`}
          address={t.asset ? "optional" : "required"}
          addressLabel="Visit address"
          defaults={{ siteAddress: null, contactPhone: t.customer.phone }}
          submit={(input) => ticketsApi.bookVisit(t.id, input)}
          onClose={() => setDialog(null)}
          onSaved={() => closeDialog("Service visit booked")}
        />
      ) : null}
    </>
  );
}

function TicketNotice({ ticket: t, isCustomer }: { ticket: TicketDetail; isCustomer: boolean }) {
  if (t.status === "resolved") {
    return (
      <div className="mb-6 rounded-lg border border-success/30 bg-success-subtle px-4 py-3 text-sm">
        <p className="font-medium">Resolved {formatDateTime(t.resolved_at)}</p>
        <p className="mt-1 whitespace-pre-line">{t.resolution_notes}</p>
        {isCustomer ? (
          <p className="mt-2">
            Is it working now? Confirm below, or tell us it is still not fixed.
          </p>
        ) : null}
      </div>
    );
  }
  if (t.status === "closed") {
    return (
      <div className="mb-6 rounded-lg border bg-secondary/40 px-4 py-3 text-sm">
        <p className="font-medium">Closed {formatDateTime(t.closed_at)}</p>
        {t.resolution_notes ? (
          <p className="mt-1 whitespace-pre-line">{t.resolution_notes}</p>
        ) : null}
      </div>
    );
  }
  if (!isCustomer && t.sla_state === "breached") {
    return (
      <div
        role="alert"
        className="mb-6 rounded-lg border border-danger/30 bg-danger-subtle px-4 py-3 text-sm"
      >
        Past its service-level deadline ({formatDateTime(t.sla_due_at)}).
      </div>
    );
  }
  return null;
}

function Timeline({ ticket: t, onChanged }: { ticket: TicketDetail; onChanged: () => void }) {
  const { user } = useSession();
  const isCustomer = user.role === "customer";
  const canComment = t.actions.includes("comment");
  const canNote = t.actions.includes("internal_note");
  const [body, setBody] = useState("");
  const [internal, setInternal] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const send = async () => {
    if (!body.trim()) {
      setError("Write something first.");
      return;
    }
    setError(null);
    setSaving(true);
    try {
      await ticketsApi.comment(t.id, body.trim(), internal && canNote);
      setBody("");
      setInternal(false);
      onChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : "The message could not be sent.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <section aria-labelledby="timeline-heading" className="rounded-lg border bg-card">
      <h2 id="timeline-heading" className="border-b px-5 py-3 text-sm font-semibold">
        Timeline
      </h2>
      <ol className="divide-y">
        {t.events.map((e) => (
          <li
            key={e.id}
            className={`px-5 py-3 text-sm ${e.is_internal ? "bg-warning-subtle/40" : ""}`}
          >
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <p className={e.event_type === "comment" ? "font-medium" : "text-muted-foreground"}>
                {describeEvent(e)}
                {e.is_internal ? (
                  <span className="ml-2 text-xs font-medium text-warning">Internal</span>
                ) : null}
              </p>
              <time dateTime={e.created_at} className="text-xs text-muted-foreground">
                {formatDateTime(e.created_at)}
              </time>
            </div>
            {e.body ? <p className="mt-1 whitespace-pre-line">{e.body}</p> : null}
          </li>
        ))}
      </ol>
      {canComment ? (
        <div className="space-y-2 border-t px-5 py-4">
          <Label htmlFor="ticket-reply">
            {isCustomer ? "Reply" : internal ? "Internal note" : "Reply to the customer"}
          </Label>
          <Textarea
            id="ticket-reply"
            rows={3}
            maxLength={4000}
            value={body}
            aria-invalid={error ? true : undefined}
            onChange={(e) => setBody(e.target.value)}
          />
          {error ? <p className="text-xs font-medium text-danger">{error}</p> : null}
          <div className="flex flex-wrap items-center justify-between gap-2">
            {canNote ? (
              <span className="flex items-center gap-2">
                <Checkbox
                  id="ticket-internal"
                  checked={internal}
                  onChange={(e) => setInternal(e.target.checked)}
                />
                <Label htmlFor="ticket-internal" className="font-normal">
                  Internal note (staff only)
                </Label>
              </span>
            ) : (
              <span />
            )}
            <Button size="sm" disabled={saving} onClick={send}>
              {saving ? "Sending…" : internal ? "Add note" : "Send"}
            </Button>
          </div>
        </div>
      ) : null}
    </section>
  );
}

function AssignDialog({
  ticket,
  onClose,
  onDone,
}: {
  ticket: TicketDetail;
  onClose: () => void;
  onDone: () => void;
}) {
  const technicians = useAsync(() => visitsApi.technicians(), []);
  const [choice, setChoice] = useState(ticket.assigned_to ?? "");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const save = async () => {
    if (!choice) {
      setError("Choose a technician.");
      return;
    }
    setSaving(true);
    try {
      await ticketsApi.assign(ticket.id, choice);
      onDone();
    } catch (e) {
      setSaving(false);
      setError(e instanceof Error ? e.message : "The ticket could not be assigned.");
    }
  };
  return (
    <Dialog
      open
      onOpenChange={(open) => (open ? undefined : onClose())}
      title={`Assign ${ticket.ticket_number}`}
      description="The technician is notified and becomes responsible for the ticket."
      footer={
        <>
          <Button variant="outline" onClick={onClose}>
            Back
          </Button>
          <Button disabled={saving} onClick={save}>
            {saving ? "Saving…" : "Assign"}
          </Button>
        </>
      }
    >
      <FormField label="Technician" required error={error ?? undefined}>
        {(control) => (
          <Select {...control} value={choice} onChange={(e) => setChoice(e.target.value)}>
            <option value="">Choose…</option>
            {(technicians.data ?? []).map((tech) => (
              <option key={tech.id} value={tech.id}>
                {tech.full_name}
              </option>
            ))}
          </Select>
        )}
      </FormField>
    </Dialog>
  );
}

function PartDialog({
  ticket,
  onClose,
  onDone,
}: {
  ticket: TicketDetail;
  onClose: () => void;
  onDone: () => void;
}) {
  const [q, setQ] = useState("");
  const [picked, setPicked] = useState<ProductListItem | null>(null);
  const [quantity, setQuantity] = useState("1");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const term = q.trim();
  const results = useAsync(
    () => (term.length >= 2 ? searchProducts(term) : Promise.resolve(null)),
    [term],
  );
  const stocked = (results.data?.items ?? []).filter((p) => p.in_stock !== null);

  const save = async () => {
    const units = Number.parseInt(quantity, 10);
    if (!picked) {
      setError("Choose the part.");
      return;
    }
    if (!Number.isInteger(units) || units < 1 || units > 100 || String(units) !== quantity.trim()) {
      setError("Enter a whole number of units between 1 and 100.");
      return;
    }
    setSaving(true);
    try {
      await ticketsApi.recordPart(ticket.id, picked.id, units);
      onDone();
    } catch (e) {
      setSaving(false);
      setError(e instanceof Error ? e.message : "The part could not be recorded.");
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => (open ? undefined : onClose())}
      title="Record a part used"
      description={`It is taken out of stock now${ticket.is_chargeable ? " and charged to the customer" : " (covered, no charge)"}.`}
      footer={
        <>
          <Button variant="outline" onClick={onClose}>
            Back
          </Button>
          <Button disabled={saving} onClick={save}>
            {saving ? "Saving…" : "Record part"}
          </Button>
        </>
      }
    >
      {picked ? (
        <div className="flex items-start justify-between gap-3 rounded-md border bg-secondary/40 px-3 py-2 text-sm">
          <div>
            <p className="font-medium">{picked.name}</p>
            <p className="font-mono text-xs text-muted-foreground">{picked.sku}</p>
          </div>
          <Button variant="ghost" size="sm" onClick={() => setPicked(null)}>
            Change
          </Button>
        </div>
      ) : (
        <div className="space-y-2">
          <Label htmlFor="part-search">Part</Label>
          <div className="relative">
            <Search
              aria-hidden
              className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground"
            />
            <Input
              id="part-search"
              className="pl-8"
              placeholder="Product name or SKU…"
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
          </div>
          {term.length >= 2 ? (
            <ul className="max-h-56 divide-y overflow-y-auto rounded-md border">
              {stocked.length === 0 ? (
                <li className="px-3 py-2 text-sm text-muted-foreground">
                  {results.status === "loading" ? "Searching…" : "No stock items match."}
                </li>
              ) : (
                stocked.map((p) => (
                  <li key={p.id}>
                    <button
                      type="button"
                      className="flex w-full items-center justify-between gap-3 px-3 py-2 text-left text-sm hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring"
                      onClick={() => setPicked(p)}
                    >
                      <span className="min-w-0">
                        <span className="block truncate font-medium">{p.name}</span>
                        <span className="font-mono text-xs text-muted-foreground">{p.sku}</span>
                      </span>
                      <span className="shrink-0 text-xs text-muted-foreground">
                        {typeof p.available === "number"
                          ? `${p.available} free`
                          : p.in_stock
                            ? "In stock"
                            : "Out of stock"}
                      </span>
                    </button>
                  </li>
                ))
              )}
            </ul>
          ) : (
            <p className="text-xs text-muted-foreground">Type at least 2 characters.</p>
          )}
        </div>
      )}
      <FormField label="Units" required>
        {(control) => (
          <Input
            {...control}
            inputMode="numeric"
            value={quantity}
            onChange={(e) => setQuantity(e.target.value)}
          />
        )}
      </FormField>
      {error ? (
        <p role="alert" className="text-sm font-medium text-danger">
          {error}
        </p>
      ) : null}
    </Dialog>
  );
}

function EditDialog({
  ticket,
  onClose,
  onDone,
}: {
  ticket: TicketDetail;
  onClose: () => void;
  onDone: () => void;
}) {
  const [priority, setPriority] = useState<TicketPriority>(ticket.priority);
  const [category, setCategory] = useState<TicketCategory>(ticket.category);
  const [chargeable, setChargeable] = useState(ticket.is_chargeable);
  const [charge, setCharge] = useState(ticket.charge_amount ?? "");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const save = async () => {
    const amount = charge.trim().replaceAll(",", "");
    if (chargeable && amount && !/^\d{1,10}(?:\.\d{1,2})?$/.test(amount)) {
      setError("Enter the charge in rupees, e.g. 1500 or 1500.50.");
      return;
    }
    setSaving(true);
    try {
      await ticketsApi.update(ticket.id, {
        version: ticket.version,
        priority,
        category,
        is_chargeable: chargeable,
        charge_amount: chargeable && amount ? amount : null,
      });
      onDone();
    } catch (e) {
      setSaving(false);
      setError(e instanceof Error ? e.message : "The ticket could not be updated.");
    }
  };
  return (
    <Dialog
      open
      onOpenChange={(open) => (open ? undefined : onClose())}
      title={`Problem type, priority and charge for ${ticket.ticket_number}`}
      description="Changing the priority recalculates the deadline from when the ticket was raised."
      footer={
        <>
          <Button variant="outline" onClick={onClose}>
            Back
          </Button>
          <Button disabled={saving} onClick={save}>
            {saving ? "Saving…" : "Save"}
          </Button>
        </>
      }
    >
      <FormField label="Problem type" required>
        {(control) => (
          <Select
            {...control}
            value={category}
            onChange={(e) => setCategory(e.target.value as TicketCategory)}
          >
            {(Object.keys(CATEGORY_LABELS) as TicketCategory[]).map((c) => (
              <option key={c} value={c}>
                {CATEGORY_LABELS[c]}
              </option>
            ))}
          </Select>
        )}
      </FormField>
      <FormField label="Priority" required>
        {(control) => (
          <Select
            {...control}
            value={priority}
            onChange={(e) => setPriority(e.target.value as TicketPriority)}
          >
            {PRIORITIES.map((p) => (
              <option key={p} value={p}>
                {PRIORITY_LABELS[p]}
              </option>
            ))}
          </Select>
        )}
      </FormField>
      <div className="flex items-center gap-2">
        <Checkbox
          id="ticket-chargeable"
          checked={chargeable}
          onChange={(e) => setChargeable(e.target.checked)}
        />
        <Label htmlFor="ticket-chargeable" className="font-normal">
          Charge the customer for this work (untick for warranty or goodwill)
        </Label>
      </div>
      <FormField
        label="Charge (₹, incl. tax)"
        hint="Visit fee and parts. Payment is collected outside the system."
      >
        {(control) => (
          <Input
            {...control}
            inputMode="decimal"
            disabled={!chargeable}
            value={charge}
            onChange={(e) => setCharge(e.target.value)}
          />
        )}
      </FormField>
      {error ? (
        <p role="alert" className="text-sm font-medium text-danger">
          {error}
        </p>
      ) : null}
    </Dialog>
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

/** The current triage suggestion for staff: what it says, who made it, and (for admins)
 * buttons to apply it or ask again. Suggestions never change the ticket by themselves. */
function TriageCard({
  ticket: t,
  busy,
  onApply,
  onRerun,
}: {
  ticket: TicketDetail;
  busy: boolean;
  onApply: () => void;
  onRerun: () => void;
}) {
  const triage = t.triage;
  const canApply = t.actions.includes("apply_triage");
  const canRerun = t.actions.includes("rerun_triage");
  return (
    <section aria-labelledby="triage-heading" className="rounded-lg border bg-card p-5 text-sm">
      <div className="flex items-start justify-between gap-2">
        <h2 id="triage-heading" className="text-sm font-semibold">
          Suggested triage
        </h2>
        {triage ? (
          <span className="text-xs text-muted-foreground">{triageSourceLabel(triage)}</span>
        ) : null}
      </div>
      {!triage ? (
        <p className="mt-2 text-muted-foreground">
          No suggestion yet. It appears a few seconds after the ticket is raised.
        </p>
      ) : (
        <>
          {triage.safety_terms.length > 0 ? (
            <p
              role="alert"
              className="mt-3 rounded-md border border-danger/30 bg-danger-subtle px-3 py-2"
            >
              Safety words found: {triage.safety_terms.join(", ")}. Treat as urgent.
            </p>
          ) : null}
          <dl className="mt-3 space-y-2">
            <div className="flex justify-between gap-3">
              <dt className="text-muted-foreground">Problem type</dt>
              <dd className="text-right font-medium">{CATEGORY_LABELS[triage.category]}</dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt className="text-muted-foreground">Priority</dt>
              <dd className="text-right font-medium">
                {PRIORITY_LABELS[triage.suggested_priority]}
              </dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt className="text-muted-foreground">Confidence</dt>
              <dd className="text-right">{confidenceText(triage.confidence)}</dd>
            </div>
          </dl>
          <p className="mt-2 text-xs text-muted-foreground">
            <span className="font-medium text-foreground">Why this priority: </span>
            {triage.priority_reason}
          </p>
          <p className="mt-3">{triage.summary}</p>
          {triage.symptoms.length > 0 ? (
            <ul className="mt-2 flex flex-wrap gap-1" aria-label="Key symptoms">
              {triage.symptoms.map((symptom) => (
                <li key={symptom} className="rounded-md bg-secondary px-2 py-0.5 text-xs">
                  {symptom}
                </li>
              ))}
            </ul>
          ) : null}
          {triage.needs_review ? (
            <p className="mt-3 text-xs text-muted-foreground">
              Low confidence: please read the description yourself.
            </p>
          ) : null}
          {triage.fallback_reason ? (
            <p className="mt-2 text-xs text-muted-foreground">{triage.fallback_reason}</p>
          ) : null}
          {triage.matches_ticket ? (
            <p className="mt-2 text-xs text-muted-foreground">
              The ticket already has this problem type and priority.
            </p>
          ) : null}
          <p className="mt-2 text-xs text-muted-foreground">
            {triage.source === "llm"
              ? "Suggested by an AI model from the complaint (contact details removed). Check before applying."
              : "Suggested by keyword rules, not AI. Check before applying."}
          </p>
        </>
      )}
      {canApply || canRerun ? (
        <div className="mt-4 flex flex-wrap gap-2">
          {canApply ? (
            <Button size="sm" disabled={busy} onClick={onApply}>
              Apply suggestion
            </Button>
          ) : null}
          {canRerun ? (
            <Button size="sm" variant="outline" disabled={busy} onClick={onRerun}>
              {triage ? "Suggest again" : "Suggest now"}
            </Button>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
