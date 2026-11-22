"use client";

import { useState } from "react";
import Link from "next/link";
import {
  ArrowRightLeft,
  CalendarClock,
  FileText,
  LoaderCircle,
  Mail,
  MapPin,
  MessageCircle,
  NotebookPen,
  Phone,
  PhoneCall,
  ShoppingCart,
  Sparkles,
  UserCheck,
  Users,
} from "lucide-react";

import { PageHeader } from "@/components/app/page-header";
import { Timeline, type TimelineItem } from "@/components/data/timeline";
import { AccessDenied, EmptyState, ErrorState } from "@/components/feedback/states";
import { useToast } from "@/components/feedback/toaster";
import { FormField } from "@/components/forms/form-field";
import { StatusBadge } from "@/components/domain/status-badge";
import { Button } from "@/components/ui/button";
import { Input, Select, Textarea } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { LeadRecommendations } from "@/features/recommendations/components/lead-recommendations";
import { can } from "@/features/session/roles";
import { useSession } from "@/features/session/session-provider";
import {
  formatDate,
  formatDateTime,
  formatMoney,
  formatRelativeDays,
  fromDateInputValue,
  todayInputValue,
} from "@/lib/format";
import { useAsync } from "@/lib/use-async";
import { useNow } from "@/lib/use-now";
import { cn } from "@/lib/utils";

import { useLeadsRepository } from "../leads-provider";
import {
  ACTIVITY_LABELS,
  ACTIVITY_TYPES,
  LEAD_SOURCE_LABELS,
  LEAD_TRANSITIONS,
  type ActivityType,
  type Lead,
  type SalesRep,
  isOpen,
  isOverdue,
} from "../types";
import {
  type ActivityFormField,
  type ActivityFormValues,
  type FieldErrors,
  validateActivity,
} from "../validation";
import { LeadScoreCard } from "./lead-score-card";
import { StatusDialog } from "./status-dialog";

const ACTIVITY_ICONS: Record<ActivityType, TimelineItem["icon"]> = {
  call: PhoneCall,
  visit: MapPin,
  whatsapp: MessageCircle,
  email: Mail,
  note: NotebookPen,
  status_change: ArrowRightLeft,
  assignment: UserCheck,
  created: Sparkles,
  quotation: FileText,
  conversion: ShoppingCart,
};

/** Activity types whose summary already says everything (no "Type ·" prefix). */
const SYSTEM_ACTIVITIES: readonly ActivityType[] = [
  "status_change",
  "assignment",
  "created",
  "quotation",
  "conversion",
];

export function LeadDetail({ id }: { id: string }) {
  const { user } = useSession();
  if (!can(user, "lead:read")) {
    return (
      <>
        <PageHeader
          title="Lead"
          breadcrumbs={[{ label: "Dashboard", href: "/app" }, { label: "Lead" }]}
        />
        <AccessDenied description="Leads are available to admins and sales executives." />
      </>
    );
  }
  return <LeadDetailContent id={id} />;
}

function LeadDetailContent({ id }: { id: string }) {
  const repository = useLeadsRepository();
  const lead = useAsync(() => repository.get(id), [id], repository);
  const reps = useAsync(() => repository.reps(), []);
  const breadcrumbs = (name: string) => [
    { label: "Dashboard", href: "/app" },
    { label: "Leads", href: "/app/leads" },
    { label: name },
  ];

  if (lead.data === undefined) {
    if (lead.status === "error") {
      return (
        <>
          <PageHeader title="Lead" breadcrumbs={breadcrumbs("Lead")} />
          <ErrorState description={lead.error?.message} onRetry={lead.reload} />
        </>
      );
    }
    return <DetailSkeleton />;
  }
  if (lead.data === null) {
    return (
      <>
        <PageHeader title="Lead not found" breadcrumbs={breadcrumbs("Not found")} />
        <EmptyState
          title="This lead does not exist"
          description="It does not exist, or it is assigned to another salesperson."
          action={
            <Button asChild variant="outline" size="sm">
              <Link href="/app/leads">Back to leads</Link>
            </Button>
          }
        />
      </>
    );
  }
  return (
    <LeadView
      lead={lead.data}
      reps={reps.data ?? []}
      breadcrumbs={breadcrumbs(lead.data.customerName)}
    />
  );
}

function LeadView({
  lead,
  reps,
  breadcrumbs,
}: {
  lead: Lead;
  reps: SalesRep[];
  breadcrumbs: { label: string; href?: string }[];
}) {
  const { user } = useSession();
  const now = useNow();
  const [statusOpen, setStatusOpen] = useState(false);
  const open = isOpen(lead.status);
  // Admins work on any lead; a salesperson only on leads assigned to them (the API checks too).
  const canWork = can(user, "lead:write") && (user.role === "admin" || lead.assignedTo === user.id);
  const canChangeStatus = canWork && LEAD_TRANSITIONS[lead.status].length > 0;

  const timeline: TimelineItem[] = lead.activities.map((activity) => ({
    id: activity.id,
    title: SYSTEM_ACTIVITIES.includes(activity.type)
      ? activity.summary
      : `${ACTIVITY_LABELS[activity.type]} · ${activity.summary}`,
    description: activity.outcome,
    meta: `${activity.actorName} · ${formatDateTime(activity.occurredAt)}`,
    icon: ACTIVITY_ICONS[activity.type],
    tone:
      activity.type === "status_change" || activity.type === "quotation"
        ? "primary"
        : activity.type === "created" || activity.type === "conversion"
          ? "success"
          : "default",
  }));

  return (
    <>
      <PageHeader
        title={lead.customerName}
        breadcrumbs={breadcrumbs}
        meta={<StatusBadge status={lead.status} />}
        description={`${lead.leadNumber} · ${lead.categoryName ?? "No category"} · created ${formatDate(lead.createdAt)}`}
        actions={
          <>
            {lead.phone ? (
              <Button variant="outline" asChild>
                <a href={`tel:${lead.phone}`}>
                  <Phone aria-hidden />
                  Call
                </a>
              </Button>
            ) : null}
            {canChangeStatus ? (
              <Button onClick={() => setStatusOpen(true)}>Change status</Button>
            ) : null}
          </>
        }
      />

      {lead.status === "lost" && lead.lostReason ? (
        <div className="mb-6 rounded-lg border border-danger/30 bg-danger-subtle px-4 py-3 text-sm">
          <span className="font-medium text-danger">Lost:</span> {lead.lostReason}
        </div>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="space-y-6">
          <section aria-labelledby="details-heading" className="rounded-lg border bg-card p-5">
            <h2 id="details-heading" className="text-sm font-semibold">
              Details
            </h2>
            <dl className="mt-4 grid gap-x-6 gap-y-4 text-sm sm:grid-cols-2">
              <Detail label="Phone">
                {lead.phone ? (
                  <a
                    href={`tel:${lead.phone}`}
                    className="font-mono hover:text-primary hover:underline"
                  >
                    {lead.phone.replace(/^\+91(\d{5})(\d{5})$/, "+91 $1 $2")}
                  </a>
                ) : (
                  "—"
                )}
              </Detail>
              <Detail label="Email">
                {lead.email ? (
                  <a href={`mailto:${lead.email}`} className="hover:text-primary hover:underline">
                    {lead.email}
                  </a>
                ) : (
                  "—"
                )}
              </Detail>
              <Detail label="City">{lead.city}</Detail>
              <Detail label="Source">{LEAD_SOURCE_LABELS[lead.source]}</Detail>
              <Detail label="Estimated value">
                <span className="tabular">{formatMoney(lead.estimatedValue)}</span>
              </Detail>
              <Detail label="Next follow-up">
                {lead.nextFollowUpAt ? (
                  <span className={cn(isOverdue(lead, now) && "font-medium text-danger")}>
                    {formatDate(lead.nextFollowUpAt)} (
                    {formatRelativeDays(lead.nextFollowUpAt, now)})
                  </span>
                ) : (
                  "—"
                )}
              </Detail>
              <Detail label="Requirements">
                {lead.requirementsComplete ? "Complete" : "Incomplete"}
              </Detail>
              <Detail label="Last activity">{formatRelativeDays(lead.lastActivityAt, now)}</Detail>
            </dl>
            {lead.notes ? (
              <p className="mt-4 border-t pt-4 text-sm whitespace-pre-line">{lead.notes}</p>
            ) : null}
          </section>

          <section aria-labelledby="activity-heading" className="rounded-lg border bg-card p-5">
            <h2 id="activity-heading" className="text-sm font-semibold">
              Activity
            </h2>
            {canWork && open ? (
              <ActivityForm lead={lead} />
            ) : !open ? (
              <p className="mt-3 rounded-md bg-secondary px-3 py-2 text-sm text-muted-foreground">
                {lead.status === "won"
                  ? "This lead became an order. Its history is kept for reference."
                  : "This lead is closed. Reopen it by changing the status to log new activity."}
              </p>
            ) : can(user, "lead:write") && lead.assignedTo === null ? (
              <p className="mt-3 rounded-md bg-secondary px-3 py-2 text-sm text-muted-foreground">
                Assign this lead to yourself to log calls, visits and notes.
              </p>
            ) : null}
            <div className="mt-6">
              <Timeline items={timeline} label={`Activity for ${lead.customerName}`} />
            </div>
          </section>
        </div>

        <aside className="space-y-6">
          <OwnerCard lead={lead} reps={reps} ownerName={lead.assignedToName} />
          <ConversionCard lead={lead} canQuote={canWork && open && can(user, "quotation:write")} />
          <LeadRecommendations leadId={lead.id} canRun={canWork && open} />
          <LeadScoreCard score={lead.score} />
        </aside>
      </div>

      <StatusDialog lead={lead} open={statusOpen} onOpenChange={setStatusOpen} />
    </>
  );
}

function Detail({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="mt-0.5">{children}</dd>
    </div>
  );
}

function OwnerCard({
  lead,
  reps,
  ownerName,
}: {
  lead: Lead;
  reps: SalesRep[];
  ownerName: string | null;
}) {
  const repository = useLeadsRepository();
  const { user } = useSession();
  const toast = useToast();
  const [selected, setSelected] = useState(lead.assignedTo ?? "");
  const [saving, setSaving] = useState(false);
  const canAssign = can(user, "lead:assign");
  const canClaim =
    !canAssign && lead.assignedTo === null && can(user, "lead:write") && isOpen(lead.status);

  const assign = async (userId: string | null) => {
    setSaving(true);
    try {
      await repository.assign(lead.id, userId);
      const name = userId === user.id ? "you" : reps.find((r) => r.id === userId)?.name;
      toast.success(name ? `Assigned to ${name}` : "Lead unassigned");
    } catch (error) {
      toast.error("Could not change the owner", error instanceof Error ? error.message : undefined);
    } finally {
      setSaving(false);
    }
  };

  return (
    <section aria-labelledby="owner-heading" className="rounded-lg border bg-card p-5">
      <h2 id="owner-heading" className="flex items-center gap-2 text-sm font-semibold">
        <Users aria-hidden className="size-4 text-muted-foreground" />
        Owner
      </h2>
      <p className={cn("mt-2 text-sm", !ownerName && "text-muted-foreground italic")}>
        {ownerName ?? "Unassigned"}
      </p>
      {canAssign && isOpen(lead.status) ? (
        <div className="mt-3 flex gap-2">
          <Select
            aria-label="Assign to"
            value={selected}
            onChange={(e) => setSelected(e.target.value)}
            className="flex-1"
          >
            <option value="">Unassigned</option>
            {reps.map((r) => (
              <option key={r.id} value={r.id}>
                {r.name}
              </option>
            ))}
          </Select>
          <Button
            variant="outline"
            disabled={saving || selected === (lead.assignedTo ?? "")}
            onClick={() => assign(selected === "" ? null : selected)}
          >
            {saving ? <LoaderCircle aria-hidden className="animate-spin" /> : null}
            Save
          </Button>
        </div>
      ) : canClaim ? (
        <Button
          variant="outline"
          className="mt-3 w-full"
          disabled={saving}
          onClick={() => assign(user.id)}
        >
          Assign to me
        </Button>
      ) : (
        <p className="mt-2 text-xs text-muted-foreground">
          {isOpen(lead.status)
            ? "Only admins can reassign leads."
            : "Closed leads keep their owner."}
        </p>
      )}
    </section>
  );
}

function ConversionCard({ lead, canQuote }: { lead: Lead; canQuote: boolean }) {
  return (
    <section aria-labelledby="conversion-heading" className="rounded-lg border bg-card p-5">
      <h2 id="conversion-heading" className="flex items-center gap-2 text-sm font-semibold">
        <FileText aria-hidden className="size-4 text-muted-foreground" />
        Quotations and conversion
      </h2>
      {lead.convertedOrderNumber ? (
        <p className="mt-2 rounded-md bg-success-subtle px-3 py-2 text-sm">
          Won: became order{" "}
          {lead.convertedOrderId ? (
            <Link
              href={`/app/orders/${lead.convertedOrderId}`}
              className="font-mono font-medium hover:underline"
            >
              {lead.convertedOrderNumber}
            </Link>
          ) : (
            <span className="font-mono font-medium">{lead.convertedOrderNumber}</span>
          )}
          {lead.closedAt ? ` on ${formatDate(lead.closedAt)}` : ""}.
        </p>
      ) : null}
      {lead.quotations.length === 0 ? (
        <p className="mt-2 text-sm text-muted-foreground">No quotations yet.</p>
      ) : (
        <ul className="mt-3 space-y-2 text-sm">
          {lead.quotations.map((q) => (
            <li key={q.id} className="flex items-center justify-between gap-2">
              <Link
                href={`/app/quotations/${q.id}`}
                className="font-mono text-xs hover:text-primary hover:underline"
              >
                {q.number}
              </Link>
              <span className="flex items-center gap-2">
                <span className="tabular">{formatMoney(q.grandTotal)}</span>
                <StatusBadge status={q.status} />
              </span>
            </li>
          ))}
        </ul>
      )}
      {canQuote ? (
        <Button asChild size="sm" variant="outline" className="mt-3 w-full">
          <Link href={`/app/quotations/new?lead=${lead.id}`}>
            <FileText aria-hidden />
            Create quotation
          </Link>
        </Button>
      ) : null}
      <p className="mt-3 border-t pt-3 text-xs text-muted-foreground">
        Sending a quotation moves the lead to Quoted; it is marked Won automatically when the
        customer accepts.
      </p>
    </section>
  );
}

const EMPTY_ACTIVITY: ActivityFormValues = {
  type: "call",
  summary: "",
  outcome: "",
  nextFollowUpDate: "",
};

function ActivityForm({ lead }: { lead: Lead }) {
  const repository = useLeadsRepository();
  const toast = useToast();
  const today = todayInputValue(useNow());
  const [values, setValues] = useState<ActivityFormValues>(EMPTY_ACTIVITY);
  const [errors, setErrors] = useState<FieldErrors<ActivityFormField>>({});
  const [saving, setSaving] = useState(false);
  const set = (field: ActivityFormField, value: string) => {
    setValues((prev) => ({ ...prev, [field]: value }));
    setErrors((prev) => ({ ...prev, [field]: undefined }));
  };

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    const result = validateActivity(values, today, fromDateInputValue);
    if (!result.ok) {
      setErrors(result.errors);
      return;
    }
    setSaving(true);
    try {
      await repository.logActivity(lead.id, result.value);
      setValues(EMPTY_ACTIVITY);
      toast.success("Activity logged");
    } catch (error) {
      toast.error("Could not log the activity", error instanceof Error ? error.message : undefined);
    } finally {
      setSaving(false);
    }
  };

  return (
    <form
      noValidate
      onSubmit={submit}
      className="mt-4 grid gap-3 rounded-md border bg-secondary/40 p-4 sm:grid-cols-[10rem_1fr]"
    >
      <FormField label="Type" required error={errors.type}>
        {(field) => (
          <Select {...field} value={values.type} onChange={(e) => set("type", e.target.value)}>
            {ACTIVITY_TYPES.map((t) => (
              <option key={t} value={t}>
                {ACTIVITY_LABELS[t]}
              </option>
            ))}
          </Select>
        )}
      </FormField>
      <FormField label="What happened?" required error={errors.summary}>
        {(field) => (
          <Textarea
            {...field}
            rows={2}
            placeholder="e.g. Discussed roof space and monthly bill"
            value={values.summary}
            onChange={(e) => set("summary", e.target.value)}
          />
        )}
      </FormField>
      <FormField label="Outcome" error={errors.outcome} className="sm:col-start-2">
        {(field) => (
          <Input
            {...field}
            placeholder="e.g. Interested, call back Friday"
            value={values.outcome}
            onChange={(e) => set("outcome", e.target.value)}
          />
        )}
      </FormField>
      <div className="flex flex-col gap-3 sm:col-start-2 sm:flex-row sm:items-end sm:justify-between">
        <FormField
          label="Move next follow-up to"
          error={errors.nextFollowUpDate}
          className="sm:w-56"
        >
          {(field) => (
            <Input
              {...field}
              type="date"
              min={today}
              value={values.nextFollowUpDate}
              onChange={(e) => set("nextFollowUpDate", e.target.value)}
            />
          )}
        </FormField>
        <Button type="submit" disabled={saving}>
          {saving ? (
            <LoaderCircle aria-hidden className="animate-spin" />
          ) : (
            <CalendarClock aria-hidden />
          )}
          Log activity
        </Button>
      </div>
    </form>
  );
}

function DetailSkeleton() {
  return (
    <div aria-busy="true" aria-label="Loading lead" className="space-y-6">
      <div className="space-y-2">
        <Skeleton className="h-4 w-48" />
        <Skeleton className="h-8 w-72" />
      </div>
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <Skeleton className="h-64" />
        <Skeleton className="h-64" />
      </div>
    </div>
  );
}
