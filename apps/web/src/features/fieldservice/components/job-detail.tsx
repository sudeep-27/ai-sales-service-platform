"use client";

import { useState } from "react";
import Link from "next/link";
import {
  Ban,
  CalendarClock,
  CircleCheck,
  MapPin,
  Phone,
  Play,
  RotateCcw,
  Truck,
} from "lucide-react";

import { PageHeader } from "@/components/app/page-header";
import { StatusBadge } from "@/components/domain/status-badge";
import { EmptyState, ErrorState } from "@/components/feedback/states";
import { useToast } from "@/components/feedback/toaster";
import { FormField } from "@/components/forms/form-field";
import { ReasonDialog } from "@/components/forms/reason-dialog";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Checkbox, Label, Textarea } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useSession } from "@/features/session/session-provider";
import { ApiError } from "@/lib/api/errors";
import { formatDate, formatDateTime, formatWindow } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

import { visitsApi, type VisitAction, type VisitDetail } from "../api";
import {
  completionProblems,
  hasCompletionProblems,
  toCompletionInput,
  type CompletionProblems,
} from "../query";
import { ScheduleDialog } from "./schedule-dialog";

const KIND_LABELS: Record<VisitDetail["type"], string> = {
  installation: "Installation",
  service: "Service visit",
  maintenance: "Maintenance visit",
  site_survey: "Site survey",
};

function trim(value: string): string {
  return value.includes(".") ? value.replace(/0+$/, "").replace(/\.$/, "") : value;
}

export function JobDetailPage({ id }: { id: string }) {
  const visit = useAsync(() => visitsApi.get(id), [id]);
  const crumbs = [
    { label: "Dashboard", href: "/app" },
    { label: "Jobs", href: "/app/jobs" },
    { label: visit.data?.appointment_number ?? "Job" },
  ];
  if (visit.status === "error" && !visit.data) {
    const notFound =
      visit.error instanceof ApiError && (visit.error.status === 404 || visit.error.status === 403);
    return (
      <>
        <PageHeader title={notFound ? "Job not found" : "Job"} breadcrumbs={crumbs} />
        {notFound ? (
          <EmptyState
            title="This job is not available"
            description="It does not exist, or you are not on its crew."
            action={
              <Button asChild variant="outline" size="sm">
                <Link href="/app/jobs">Back to jobs</Link>
              </Button>
            }
          />
        ) : (
          <ErrorState description={visit.error?.message} onRetry={visit.reload} />
        )}
      </>
    );
  }
  if (!visit.data) {
    return (
      <div className="space-y-4" aria-busy="true" aria-label="Loading job">
        <Skeleton className="h-10 w-72" />
        <Skeleton className="h-64" />
      </div>
    );
  }
  return <JobView visit={visit.data} crumbs={crumbs} onChanged={visit.reload} />;
}

type Dialogs = "complete" | "revisit" | "cancel" | "reschedule" | null;

function JobView({
  visit: v,
  crumbs,
  onChanged,
}: {
  visit: VisitDetail;
  crumbs: { label: string; href?: string }[];
  onChanged: () => void;
}) {
  const { user } = useSession();
  const toast = useToast();
  const isCustomer = user.role === "customer";
  const has = (action: VisitAction) => v.actions.includes(action);
  const [dialog, setDialog] = useState<Dialogs>(null);
  const [busy, setBusy] = useState(false);

  const step = async (run: () => Promise<VisitDetail>, done: string) => {
    setBusy(true);
    try {
      await run();
      toast.success(done);
    } catch (error) {
      toast.error("That did not work", error instanceof Error ? error.message : undefined);
    } finally {
      setBusy(false);
      onChanged();
    }
  };

  const contact = v.contact_phone ?? v.customer_phone;
  const mapLink = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(v.site_address)}`;

  return (
    <>
      <PageHeader
        title={v.appointment_number}
        breadcrumbs={
          isCustomer
            ? [{ label: "Dashboard", href: "/app" }, { label: v.appointment_number }]
            : crumbs
        }
        meta={<StatusBadge status={v.status} />}
        description={`${KIND_LABELS[v.type]} · ${formatWindow(v.scheduled_start, v.scheduled_end)}`}
        actions={
          <>
            {has("reschedule") ? (
              <Button variant="outline" onClick={() => setDialog("reschedule")}>
                <CalendarClock aria-hidden />
                Move
              </Button>
            ) : null}
            {has("cancel") ? (
              <Button variant="ghost" onClick={() => setDialog("cancel")}>
                <Ban aria-hidden />
                Cancel visit
              </Button>
            ) : null}
            {has("en_route") ? (
              <Button
                variant="outline"
                disabled={busy}
                onClick={() =>
                  step(
                    () => visitsApi.enRoute(v.id),
                    "The customer has been told you are on the way.",
                  )
                }
              >
                <Truck aria-hidden />
                On my way
              </Button>
            ) : null}
            {has("start") ? (
              <Button
                disabled={busy}
                onClick={() => step(() => visitsApi.start(v.id), "Job started")}
              >
                <Play aria-hidden />
                Start job
              </Button>
            ) : null}
            {has("revisit") ? (
              <Button variant="outline" onClick={() => setDialog("revisit")}>
                <RotateCcw aria-hidden />
                Needs another visit
              </Button>
            ) : null}
            {has("complete") ? (
              <Button onClick={() => setDialog("complete")}>
                <CircleCheck aria-hidden />
                Complete
              </Button>
            ) : null}
          </>
        }
      />

      <VisitNotice visit={v} />

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="space-y-6">
          {v.type !== "installation" ? (
            <section
              aria-labelledby="about-heading"
              className="rounded-lg border bg-card p-5 text-sm"
            >
              <h2 id="about-heading" className="text-sm font-semibold">
                {v.type === "service" ? "The problem" : "Maintenance task"}
              </h2>
              <p className="mt-2 font-medium">{v.about ?? "—"}</p>
              {v.product_name ? <p className="text-muted-foreground">{v.product_name}</p> : null}
              {v.ticket_id ? (
                <Link
                  href={`/app/tickets/${v.ticket_id}`}
                  className="mt-2 inline-block text-xs hover:text-primary hover:underline"
                >
                  Open ticket {v.ticket_number}
                </Link>
              ) : null}
            </section>
          ) : null}
          {v.type === "installation" ? (
            <section aria-labelledby="items-heading" className="rounded-lg border bg-card">
              <h2 id="items-heading" className="border-b px-5 py-3 text-sm font-semibold">
                What to install
              </h2>
              {v.items.length === 0 ? (
                <p className="px-5 py-4 text-sm text-muted-foreground">No items.</p>
              ) : (
                <ul className="divide-y">
                  {v.items.map((item) => (
                    <li
                      key={item.line_no}
                      className="flex items-start justify-between gap-3 px-5 py-3 text-sm"
                    >
                      <div className="min-w-0">
                        <p className="font-medium">{item.description}</p>
                        <p className="font-mono text-xs text-muted-foreground">{item.sku}</p>
                      </div>
                      <p className="tabular shrink-0 text-right">
                        × {trim(item.quantity)}
                        {!item.stocked ? (
                          <span className="block text-xs text-muted-foreground">service</span>
                        ) : null}
                      </p>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          ) : null}

          {v.assets.length > 0 ? (
            <section aria-labelledby="assets-heading" className="rounded-lg border bg-card">
              <h2 id="assets-heading" className="border-b px-5 py-3 text-sm font-semibold">
                Registered to the customer
              </h2>
              <ul className="divide-y">
                {v.assets.map((a) => (
                  <li
                    key={a.id}
                    className="flex flex-wrap items-start justify-between gap-3 px-5 py-3 text-sm"
                  >
                    <div className="min-w-0">
                      {user.role !== "technician" ? (
                        <Link
                          href={`/app/assets/${a.id}`}
                          className="font-medium hover:text-primary hover:underline"
                        >
                          {a.product_name}
                        </Link>
                      ) : (
                        <p className="font-medium">{a.product_name}</p>
                      )}
                      <p className="font-mono text-xs text-muted-foreground">
                        {a.serial_numbers.length > 0
                          ? a.serial_numbers.join(", ")
                          : "No serial number recorded"}
                      </p>
                    </div>
                    <p className="text-xs text-muted-foreground">
                      {a.warranty_ends_on
                        ? `Warranty until ${formatDate(a.warranty_ends_on)}`
                        : "No warranty"}
                    </p>
                  </li>
                ))}
              </ul>
            </section>
          ) : null}

          <section aria-labelledby="checklist-heading" className="rounded-lg border bg-card">
            <h2 id="checklist-heading" className="border-b px-5 py-3 text-sm font-semibold">
              {v.status === "completed" ? "Checklist (done)" : "Checklist to complete"}
            </h2>
            <ul className="space-y-2 px-5 py-4 text-sm">
              {v.checklist.map((entry) => (
                <li key={entry.label} className="flex items-start gap-2">
                  <CircleCheck
                    aria-hidden
                    className={`mt-0.5 size-4 shrink-0 ${entry.done ? "text-success" : "text-muted-foreground/40"}`}
                  />
                  <span>
                    {entry.label}
                    <span className="sr-only">{entry.done ? " (done)" : " (not done yet)"}</span>
                  </span>
                </li>
              ))}
            </ul>
            {v.completion_notes ? (
              <p className="border-t px-5 py-3 text-sm">
                <span className="text-muted-foreground">Notes: </span>
                {v.completion_notes}
              </p>
            ) : null}
          </section>
        </div>

        <aside className="space-y-6">
          <section
            aria-labelledby="where-heading"
            className="rounded-lg border bg-card p-5 text-sm"
          >
            <h2 id="where-heading" className="text-sm font-semibold">
              Where
            </h2>
            <p className="mt-2 font-medium">{v.customer_name}</p>
            <p className="whitespace-pre-line">{v.site_address}</p>
            <div className="mt-3 flex flex-wrap gap-2">
              {!isCustomer ? (
                <Button asChild variant="outline" size="sm">
                  <a href={mapLink} target="_blank" rel="noopener noreferrer">
                    <MapPin aria-hidden />
                    Map
                  </a>
                </Button>
              ) : null}
              {!isCustomer && contact ? (
                <Button asChild variant="outline" size="sm">
                  <a href={`tel:${contact}`}>
                    <Phone aria-hidden />
                    {contact}
                  </a>
                </Button>
              ) : null}
            </div>
          </section>
          <section aria-labelledby="crew-heading" className="rounded-lg border bg-card p-5 text-sm">
            <h2 id="crew-heading" className="text-sm font-semibold">
              {isCustomer ? "Your technicians" : "Crew"}
            </h2>
            <ul className="mt-2 space-y-1">
              {v.technicians.map((t) => (
                <li key={t.id} className="flex justify-between gap-2">
                  <span>{t.full_name}</span>
                  {t.phone ? (
                    <span className="font-mono text-xs text-muted-foreground">{t.phone}</span>
                  ) : null}
                </li>
              ))}
            </ul>
          </section>
          {v.instructions ? (
            <section
              aria-labelledby="notes-heading"
              className="rounded-lg border bg-card p-5 text-sm"
            >
              <h2 id="notes-heading" className="text-sm font-semibold">
                Notes for the crew
              </h2>
              <p className="mt-2 whitespace-pre-line">{v.instructions}</p>
            </section>
          ) : null}
          <section aria-labelledby="facts-heading" className="rounded-lg border bg-card p-5">
            <h2 id="facts-heading" className="text-sm font-semibold">
              Details
            </h2>
            <dl className="mt-3 space-y-2 text-sm">
              {v.order_id ? (
                <Fact label="Order">
                  {user.role === "technician" ? (
                    <span className="font-mono">{v.order_number}</span>
                  ) : (
                    <Link
                      href={`/app/orders/${v.order_id}`}
                      className="font-mono hover:text-primary hover:underline"
                    >
                      {v.order_number}
                    </Link>
                  )}
                </Fact>
              ) : null}
              {v.started_at ? <Fact label="Started">{formatDateTime(v.started_at)}</Fact> : null}
              {v.completed_at ? (
                <Fact label="Completed">{formatDateTime(v.completed_at)}</Fact>
              ) : null}
              {!isCustomer && v.created_by_name ? (
                <Fact label="Booked by">{v.created_by_name}</Fact>
              ) : null}
            </dl>
          </section>
        </aside>
      </div>

      {dialog === "complete" ? (
        <CompleteDialog
          visit={v}
          onClose={() => setDialog(null)}
          onDone={() => {
            setDialog(null);
            toast.success(
              "Installation complete",
              "Stock issued and the products are registered to the customer.",
            );
            onChanged();
          }}
        />
      ) : null}
      {dialog === "revisit" ? (
        <ReasonDialog
          title="This job needs another visit"
          description="The order stays in progress with its stock reserved, and the office is asked to book another visit."
          confirmLabel="Mark as needing another visit"
          keepLabel="Back"
          tone="default"
          hint="What is missing or blocked? For example: roof clamps missing, no power on site."
          onClose={() => setDialog(null)}
          onConfirm={async (reason) => {
            await visitsApi.revisit(v.id, reason);
            toast.success("The office has been told to book another visit.");
            setDialog(null);
            onChanged();
          }}
        />
      ) : null}
      {dialog === "cancel" ? (
        <ReasonDialog
          title={`Cancel visit ${v.appointment_number}?`}
          description="The technicians are freed and the customer is told. The order goes back to waiting for a visit."
          confirmLabel="Cancel visit"
          hint="For example: customer travelling, site not ready."
          onClose={() => setDialog(null)}
          onConfirm={async (reason) => {
            await visitsApi.cancel(v.id, reason);
            toast.success("Visit cancelled");
            setDialog(null);
            onChanged();
          }}
        />
      ) : null}
      {dialog === "reschedule" ? (
        <ScheduleDialog
          mode="reschedule"
          visit={v}
          onClose={() => setDialog(null)}
          onSaved={() => {
            setDialog(null);
            toast.success("Visit moved", "The customer and the crew have been told.");
            onChanged();
          }}
        />
      ) : null}
    </>
  );
}

function VisitNotice({ visit: v }: { visit: VisitDetail }) {
  if (v.status === "cancelled") {
    return (
      <div className="mb-6 rounded-lg border border-danger/30 bg-danger-subtle px-4 py-3 text-sm">
        Cancelled {formatDateTime(v.cancelled_at)}
        {v.cancelled_by_name ? ` by ${v.cancelled_by_name}` : ""}: {v.cancel_reason}
      </div>
    );
  }
  if (v.status === "needs_revisit") {
    return (
      <div className="mb-6 rounded-lg border border-warning/30 bg-warning-subtle px-4 py-3 text-sm">
        Needs another visit: {v.revisit_reason}
      </div>
    );
  }
  if (v.status === "completed") {
    return (
      <div className="mb-6 rounded-lg border border-success/30 bg-success-subtle px-4 py-3 text-sm">
        Completed {formatDateTime(v.completed_at)}.
      </div>
    );
  }
  return null;
}

function CompleteDialog({
  visit,
  onClose,
  onDone,
}: {
  visit: VisitDetail;
  onClose: () => void;
  onDone: () => void;
}) {
  const labels = visit.checklist.map((c) => c.label);
  const [checked, setChecked] = useState<Record<string, boolean>>({});
  const [serials, setSerials] = useState<Record<number, string>>({});
  const [notes, setNotes] = useState("");
  const [problems, setProblems] = useState<CompletionProblems>({ serials: {} });
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const lines = visit.items.map((i) => ({
    line_no: i.line_no,
    units: i.units,
    stocked: i.stocked,
  }));
  const stocked = visit.items.filter((i) => i.stocked);

  const save = async () => {
    const found = completionProblems(labels, checked, lines, serials);
    setProblems(found);
    setFormError(null);
    if (hasCompletionProblems(found)) return;
    setSaving(true);
    try {
      await visitsApi.complete(
        visit.id,
        toCompletionInput(visit.version, labels, checked, lines, serials, notes),
      );
      onDone();
    } catch (error) {
      setSaving(false);
      if (error instanceof ApiError && error.fieldErrors.length > 0) {
        setFormError(`${error.message} ${error.fieldErrors.map((e) => e.message).join(" ")}`);
      } else {
        setFormError(error instanceof Error ? error.message : "The job could not be completed.");
      }
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => (open ? undefined : onClose())}
      title={`Complete ${visit.appointment_number}`}
      description={
        visit.type === "installation"
          ? "Stock is issued and each product is registered to the customer with its warranty. This cannot be undone."
          : visit.type === "maintenance"
            ? "The maintenance task is marked done and the next one is planned. This cannot be undone."
            : "The visit is recorded as done. Resolve the ticket separately once the problem is fixed."
      }
      className="max-w-2xl"
      footer={
        <>
          <Button variant="outline" onClick={onClose}>
            Not yet
          </Button>
          <Button onClick={save} disabled={saving}>
            {saving ? "Completing…" : "Complete job"}
          </Button>
        </>
      }
    >
      <fieldset
        className="space-y-2"
        aria-describedby={problems.checklist ? "checklist-error" : undefined}
      >
        <legend className="text-sm font-medium">Checklist</legend>
        {labels.map((label, index) => {
          const id = `step-${index}`;
          return (
            <div key={label} className="flex items-start gap-2">
              <Checkbox
                id={id}
                className="mt-0.5"
                checked={Boolean(checked[label])}
                onChange={(e) => setChecked((c) => ({ ...c, [label]: e.target.checked }))}
              />
              <Label htmlFor={id} className="font-normal">
                {label}
              </Label>
            </div>
          );
        })}
        {problems.checklist ? (
          <p id="checklist-error" className="text-xs font-medium text-danger">
            {problems.checklist}
          </p>
        ) : null}
      </fieldset>

      {stocked.length > 0 ? (
        <div className="space-y-3">
          <p className="text-sm font-medium">Serial numbers</p>
          {stocked.map((item) => (
            <FormField
              key={item.line_no}
              label={`${item.description} (${item.units} unit${item.units === 1 ? "" : "s"})`}
              error={problems.serials[item.line_no]}
              hint="One per line, from the label on the unit or its box."
            >
              {(control) => (
                <Textarea
                  {...control}
                  rows={Math.min(4, Math.max(1, item.units))}
                  className="font-mono"
                  value={serials[item.line_no] ?? ""}
                  onChange={(e) => setSerials((s) => ({ ...s, [item.line_no]: e.target.value }))}
                />
              )}
            </FormField>
          ))}
        </div>
      ) : null}

      <FormField label="Notes" hint="Anything the office or the next technician should know.">
        {(control) => (
          <Textarea
            {...control}
            rows={2}
            maxLength={2000}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
          />
        )}
      </FormField>

      {formError ? (
        <p role="alert" className="text-sm font-medium text-danger">
          {formError}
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
