"use client";

import { useState } from "react";
import Link from "next/link";
import { CalendarPlus, MessageSquareWarning } from "lucide-react";

import { PageHeader } from "@/components/app/page-header";
import { StatusBadge } from "@/components/domain/status-badge";
import { EmptyState, ErrorState } from "@/components/feedback/states";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/feedback/toaster";
import { Skeleton } from "@/components/ui/skeleton";
import { can } from "@/features/session/roles";
import { useSession } from "@/features/session/session-provider";
import { ticketsApi } from "@/features/support/api";
import { ApiError } from "@/lib/api/errors";
import { formatDate, formatDateTime } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

import { assetsApi, maintenanceApi, type AssetDetail } from "../api";
import { warrantyBadge } from "../query";
import { ScheduleDialog } from "./schedule-dialog";

const WARRANTY_TYPES: Record<AssetDetail["warranties"][number]["type"], string> = {
  manufacturer: "Manufacturer warranty",
  installer: "Installation warranty",
  amc: "Maintenance contract (AMC)",
};

export function AssetDetailPage({ id }: { id: string }) {
  const { user } = useSession();
  const toast = useToast();
  const asset = useAsync(() => assetsApi.get(id), [id]);
  const tickets = useAsync(
    () => (can(user, "ticket:read") ? ticketsApi.forAsset(id) : Promise.resolve(null)),
    [id, user.role],
  );
  const [booking, setBooking] = useState<AssetDetail["maintenance"][number] | null>(null);
  const listLabel = user.role === "customer" ? "My products" : "Installed products";
  const crumbs = [
    { label: "Dashboard", href: "/app" },
    { label: listLabel, href: "/app/assets" },
    { label: asset.data?.product_name ?? "Product" },
  ];
  if (asset.status === "error" && !asset.data) {
    const notFound =
      asset.error instanceof ApiError && (asset.error.status === 404 || asset.error.status === 403);
    return (
      <>
        <PageHeader title={notFound ? "Product not found" : "Product"} breadcrumbs={crumbs} />
        {notFound ? (
          <EmptyState
            title="This product is not available"
            description="It does not exist or belongs to someone else."
            action={
              <Button asChild variant="outline" size="sm">
                <Link href="/app/assets">Back to {listLabel.toLowerCase()}</Link>
              </Button>
            }
          />
        ) : (
          <ErrorState description={asset.error?.message} onRetry={asset.reload} />
        )}
      </>
    );
  }
  if (!asset.data) {
    return (
      <div className="space-y-4" aria-busy="true" aria-label="Loading product">
        <Skeleton className="h-10 w-72" />
        <Skeleton className="h-64" />
      </div>
    );
  }
  const a = asset.data;
  const isCustomer = user.role === "customer";
  const canPlan = can(user, "appointment:write");

  return (
    <>
      <PageHeader
        title={a.product_name}
        breadcrumbs={crumbs}
        meta={<StatusBadge status={warrantyBadge(a.warranty_state)} />}
        description={`${a.sku}${a.quantity > 1 ? ` × ${a.quantity}` : ""} · installed ${formatDate(a.installed_on)}`}
        actions={
          can(user, "ticket:create") ? (
            <Button asChild variant={isCustomer ? "default" : "outline"}>
              <Link href={`/app/tickets/new?asset=${encodeURIComponent(a.id)}`}>
                <MessageSquareWarning aria-hidden />
                Report a problem
              </Link>
            </Button>
          ) : null
        }
      />

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="space-y-6">
          <section aria-labelledby="warranty-heading" className="rounded-lg border bg-card">
            <h2 id="warranty-heading" className="border-b px-5 py-3 text-sm font-semibold">
              Warranty
            </h2>
            {a.warranties.length === 0 ? (
              <p className="px-5 py-4 text-sm text-muted-foreground">
                This product has no warranty on record.
              </p>
            ) : (
              <ul className="divide-y">
                {a.warranties.map((w) => (
                  <li
                    key={w.id}
                    className="flex flex-wrap items-start justify-between gap-3 px-5 py-3 text-sm"
                  >
                    <div>
                      <p className="font-medium">{WARRANTY_TYPES[w.type]}</p>
                      <p className="text-xs text-muted-foreground">
                        {formatDate(w.starts_on)} to {formatDate(w.ends_on)}
                      </p>
                      {w.terms ? <p className="mt-1 text-xs">{w.terms}</p> : null}
                    </div>
                    <StatusBadge status={warrantyBadge(w.state)} />
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section aria-labelledby="maintenance-heading" className="rounded-lg border bg-card">
            <h2 id="maintenance-heading" className="border-b px-5 py-3 text-sm font-semibold">
              Maintenance
            </h2>
            {a.maintenance.length === 0 ? (
              <p className="px-5 py-4 text-sm text-muted-foreground">
                No routine maintenance is planned for this product.
              </p>
            ) : (
              <ul className="divide-y">
                {a.maintenance.map((m) => (
                  <li
                    key={m.id}
                    className="flex flex-wrap items-start justify-between gap-3 px-5 py-3 text-sm"
                  >
                    <div>
                      <p className="font-medium">{m.task}</p>
                      <p className="text-xs text-muted-foreground">
                        {m.status === "done"
                          ? `Done ${formatDate(m.closed_on)} (was due ${formatDate(m.due_on)})`
                          : m.status === "skipped"
                            ? `Skipped: ${m.skip_reason ?? ""}`
                            : `Due ${formatDate(m.due_on)}`}
                      </p>
                      {m.appointment_id && !isCustomer ? (
                        <Link
                          href={`/app/jobs/${m.appointment_id}`}
                          className="text-xs hover:text-primary hover:underline"
                        >
                          View the visit
                        </Link>
                      ) : null}
                    </div>
                    <span className="flex items-center gap-2">
                      <StatusBadge status={m.status} />
                      {canPlan && m.status === "upcoming" && a.status === "active" ? (
                        <Button size="sm" variant="outline" onClick={() => setBooking(m)}>
                          <CalendarPlus aria-hidden />
                          Book visit
                        </Button>
                      ) : null}
                    </span>
                  </li>
                ))}
              </ul>
            )}
            {isCustomer ? (
              <p className="border-t px-5 py-3 text-xs text-muted-foreground">
                We will contact you before maintenance is due.
              </p>
            ) : null}
          </section>

          {tickets.data ? (
            <section aria-labelledby="tickets-heading" className="rounded-lg border bg-card">
              <h2 id="tickets-heading" className="border-b px-5 py-3 text-sm font-semibold">
                Service requests
              </h2>
              {tickets.data.items.length === 0 ? (
                <p className="px-5 py-4 text-sm text-muted-foreground">
                  No problems reported for this product.
                </p>
              ) : (
                <ul className="divide-y">
                  {tickets.data.items.map((t) => (
                    <li
                      key={t.id}
                      className="flex flex-wrap items-start justify-between gap-3 px-5 py-3 text-sm"
                    >
                      <div className="min-w-0">
                        <Link
                          href={`/app/tickets/${t.id}`}
                          className="font-medium hover:text-primary hover:underline"
                        >
                          {t.subject}
                        </Link>
                        <p className="font-mono text-xs text-muted-foreground">
                          {t.ticket_number} · {formatDateTime(t.created_at)}
                        </p>
                      </div>
                      <StatusBadge status={t.status} />
                    </li>
                  ))}
                </ul>
              )}
            </section>
          ) : null}
        </div>

        <aside className="space-y-6">
          <section
            aria-labelledby="serials-heading"
            className="rounded-lg border bg-card p-5 text-sm"
          >
            <h2 id="serials-heading" className="text-sm font-semibold">
              Serial numbers
            </h2>
            {a.serial_numbers.length === 0 ? (
              <p className="mt-2 text-muted-foreground">None recorded.</p>
            ) : (
              <ul className="mt-2 space-y-1 font-mono text-xs">
                {a.serial_numbers.map((s) => (
                  <li key={s}>{s}</li>
                ))}
              </ul>
            )}
          </section>
          <section aria-labelledby="facts-heading" className="rounded-lg border bg-card p-5">
            <h2 id="facts-heading" className="text-sm font-semibold">
              Details
            </h2>
            <dl className="mt-3 space-y-2 text-sm">
              {!isCustomer ? <Fact label="Customer">{a.customer_name}</Fact> : null}
              <Fact label="Address">{a.site_address}</Fact>
              {a.order_id ? (
                <Fact label="Order">
                  <Link
                    href={`/app/orders/${a.order_id}`}
                    className="font-mono hover:text-primary hover:underline"
                  >
                    {a.order_number}
                  </Link>
                </Fact>
              ) : null}
              {a.appointment_id ? (
                <Fact label="Installed on visit">
                  <Link
                    href={`/app/jobs/${a.appointment_id}`}
                    className="font-mono hover:text-primary hover:underline"
                  >
                    {a.appointment_number}
                  </Link>
                </Fact>
              ) : null}
            </dl>
          </section>
        </aside>
      </div>
      {booking ? (
        <ScheduleDialog
          mode="book"
          title={`Book maintenance: ${booking.task}`}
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
            asset.reload();
          }}
        />
      ) : null}
    </>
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
