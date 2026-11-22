"use client";

import { useState } from "react";
import Link from "next/link";
import { CalendarPlus, SkipForward } from "lucide-react";

import { PageHeader } from "@/components/app/page-header";
import { DataTable, EmptyState, Pagination, type Column } from "@/components/data/data-table";
import { SearchInput } from "@/components/data/search-input";
import { StatusBadge } from "@/components/domain/status-badge";
import { AccessDenied } from "@/components/feedback/states";
import { useToast } from "@/components/feedback/toaster";
import { ReasonDialog } from "@/components/forms/reason-dialog";
import { Button } from "@/components/ui/button";
import { Label, Select } from "@/components/ui/input";
import { can } from "@/features/session/roles";
import { useSession } from "@/features/session/session-provider";
import { formatDate, formatDateTime } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

import { maintenanceApi, type MaintenanceItem, type MaintenanceStatusFilter } from "../api";
import { ScheduleDialog } from "./schedule-dialog";

const VIEWS: { value: MaintenanceStatusFilter; label: string }[] = [
  { value: "due", label: "To book" },
  { value: "scheduled", label: "Booked" },
  { value: "done", label: "Done" },
  { value: "skipped", label: "Skipped" },
  { value: "all", label: "Everything" },
];

const WINDOWS = [30, 60, 90, 180, 365];

export function MaintenanceList() {
  const { user } = useSession();
  if (!can(user, "appointment:write")) {
    return (
      <>
        <PageHeader
          title="Maintenance"
          breadcrumbs={[{ label: "Dashboard", href: "/app" }, { label: "Maintenance" }]}
        />
        <AccessDenied description="Maintenance planning is for admins and sales executives." />
      </>
    );
  }
  return <MaintenanceContent />;
}

function MaintenanceContent() {
  const toast = useToast();
  const [view, setView] = useState<MaintenanceStatusFilter>("due");
  const [within, setWithin] = useState(30);
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const list = useAsync(() => maintenanceApi.list(view, within, q, page), [view, within, q, page]);
  const [booking, setBooking] = useState<MaintenanceItem | null>(null);
  const [skipping, setSkipping] = useState<MaintenanceItem | null>(null);

  const columns: Column<MaintenanceItem>[] = [
    {
      id: "due",
      header: "Due",
      cell: (m) => (
        <div className="space-y-1">
          <p className="font-medium">{formatDate(m.due_on)}</p>
          {m.overdue ? <StatusBadge status="overdue" /> : null}
        </div>
      ),
    },
    {
      id: "product",
      header: "Product and customer",
      cell: (m) => (
        <div className="min-w-0">
          <Link
            href={`/app/assets/${m.asset_id}`}
            className="font-medium hover:text-primary hover:underline"
          >
            {m.product_name}
          </Link>
          <p className="text-xs text-muted-foreground">{m.customer_name}</p>
          <p className="truncate text-xs text-muted-foreground">{m.site_address}</p>
        </div>
      ),
    },
    { id: "task", header: "Task", className: "hidden md:table-cell", cell: (m) => m.task },
    {
      id: "status",
      header: "Status",
      cell: (m) =>
        m.appointment_id ? (
          <div className="space-y-1">
            <StatusBadge status={m.status} />
            <Link
              href={`/app/jobs/${m.appointment_id}`}
              className="block text-xs hover:text-primary hover:underline"
            >
              {m.appointment_number} · {formatDateTime(m.scheduled_start)}
            </Link>
          </div>
        ) : (
          <StatusBadge status={m.status} />
        ),
    },
    {
      id: "actions",
      header: "Actions",
      align: "right",
      cell: (m) =>
        m.status === "upcoming" ? (
          <span className="flex justify-end gap-1">
            <Button size="sm" onClick={() => setBooking(m)}>
              <CalendarPlus aria-hidden />
              Book
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setSkipping(m)}>
              <SkipForward aria-hidden />
              Skip
            </Button>
          </span>
        ) : null,
    },
  ];

  return (
    <>
      <PageHeader
        title="Maintenance"
        description="Routine maintenance for installed products. Book a visit, or skip a round; completing a visit plans the next one."
        breadcrumbs={[{ label: "Dashboard", href: "/app" }, { label: "Maintenance" }]}
      />
      <div className="mb-4 flex flex-wrap gap-2" role="group" aria-label="Show">
        {VIEWS.map((v) => (
          <Button
            key={v.value}
            size="sm"
            variant={view === v.value ? "default" : "outline"}
            aria-pressed={view === v.value}
            onClick={() => {
              setView(v.value);
              setPage(1);
            }}
          >
            {v.label}
          </Button>
        ))}
      </div>
      <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <SearchInput
          className="sm:col-span-2"
          label="Search maintenance"
          placeholder="Product, customer, task or address…"
          value={q}
          onChange={(value) => {
            setQ(value);
            setPage(1);
          }}
        />
        {view === "due" ? (
          <div>
            <Label htmlFor="maintenance-window" className="sr-only">
              Due within
            </Label>
            <Select
              id="maintenance-window"
              value={String(within)}
              onChange={(e) => {
                setWithin(Number(e.target.value));
                setPage(1);
              }}
            >
              {WINDOWS.map((d) => (
                <option key={d} value={d}>
                  Due within {d} days (and overdue)
                </option>
              ))}
            </Select>
          </div>
        ) : null}
      </div>

      <DataTable
        caption="Maintenance tasks"
        columns={columns}
        rows={list.data?.items}
        getRowId={(m) => m.id}
        status={list.status}
        error={list.error}
        onRetry={list.reload}
        empty={
          <EmptyState
            title={view === "due" ? "Nothing to book" : "Nothing here"}
            description={
              view === "due"
                ? "No maintenance is due in this period. Try a longer period."
                : "Maintenance tasks are planned automatically when products are installed."
            }
          />
        }
        footer={
          list.data && list.data.total > 0 ? (
            <Pagination
              page={list.data.page}
              pageSize={list.data.page_size}
              total={list.data.total}
              onPageChange={setPage}
              noun="tasks"
            />
          ) : null
        }
      />

      {booking ? (
        <ScheduleDialog
          mode="book"
          title={`Book maintenance: ${booking.product_name}`}
          address="optional"
          addressLabel="Visit address"
          defaults={{ siteAddress: null, contactPhone: null }}
          submit={(input) => maintenanceApi.book(booking.id, input)}
          onClose={() => setBooking(null)}
          onSaved={() => {
            setBooking(null);
            toast.success(
              "Maintenance visit booked",
              "The customer and the technicians have been notified.",
            );
            list.reload();
          }}
        />
      ) : null}
      {skipping ? (
        <ReasonDialog
          title={`Skip ${skipping.task.toLowerCase()}?`}
          description={`For ${skipping.product_name} (${skipping.customer_name}). The next round is planned automatically.`}
          confirmLabel="Skip this round"
          keepLabel="Back"
          tone="default"
          hint="For example: customer declined, done by the customer, product removed."
          onClose={() => setSkipping(null)}
          onConfirm={async (reason) => {
            await maintenanceApi.skip(skipping.id, reason);
            setSkipping(null);
            toast.success("Skipped; the next round is planned.");
            list.reload();
          }}
        />
      ) : null}
    </>
  );
}
