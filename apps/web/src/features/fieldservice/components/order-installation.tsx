"use client";

import { useState } from "react";
import Link from "next/link";
import { CalendarPlus } from "lucide-react";

import { StatusBadge } from "@/components/domain/status-badge";
import { useToast } from "@/components/feedback/toaster";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { JobFeedbackCard } from "@/features/feedback/components/feedback-cards";
import { useSession } from "@/features/session/session-provider";
import { formatWindow } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

import { visitsApi } from "../api";
import { ScheduleDialog } from "./schedule-dialog";

/**
 * The installation side of an order: its visits and, for staff who may book, a button to
 * book the next one. Whether booking is possible comes from the server.
 */
export function OrderInstallationCard({
  orderId,
  orderNumber,
  orderVersion,
  onChanged,
}: {
  orderId: string;
  orderNumber: string;
  /** Changes whenever the order does, so this card reloads with it. */
  orderVersion: number;
  onChanged: () => void;
}) {
  const { user } = useSession();
  const toast = useToast();
  const isCustomer = user.role === "customer";
  const installation = useAsync(() => visitsApi.forOrder(orderId), [orderId, orderVersion]);
  const [booking, setBooking] = useState(false);
  const data = installation.data;

  return (
    <section aria-labelledby="installation-heading" className="rounded-lg border bg-card">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b px-5 py-3">
        <h2 id="installation-heading" className="text-sm font-semibold">
          Installation
        </h2>
        {data?.can_schedule ? (
          <Button size="sm" onClick={() => setBooking(true)}>
            <CalendarPlus aria-hidden />
            {data.visits.length > 0 ? "Book another visit" : "Book installation"}
          </Button>
        ) : null}
      </div>
      {data === undefined ? (
        installation.status === "error" ? (
          <p className="px-5 py-4 text-sm text-danger">
            Could not load the installation. {installation.error?.message}
          </p>
        ) : (
          <div className="p-5">
            <Skeleton className="h-12" />
          </div>
        )
      ) : (
        <>
          {data.visits.length === 0 ? (
            <p className="px-5 py-4 text-sm text-muted-foreground">
              {isCustomer
                ? "We will contact you to agree an installation date."
                : "No visit booked yet."}
            </p>
          ) : (
            <ul className="divide-y">
              {data.visits.map((v) => (
                <li
                  key={v.id}
                  className="flex flex-wrap items-start justify-between gap-3 px-5 py-3 text-sm"
                >
                  <div className="min-w-0 space-y-0.5">
                    <p className="font-medium">
                      {formatWindow(v.scheduled_start, v.scheduled_end)}
                    </p>
                    <p className="text-xs text-muted-foreground">
                      <Link
                        href={`/app/jobs/${v.id}`}
                        className="font-mono hover:text-primary hover:underline"
                      >
                        {v.appointment_number}
                      </Link>
                      {v.technicians.length > 0
                        ? ` · ${v.technicians.map((t) => t.full_name).join(", ")}`
                        : ""}
                    </p>
                    {!isCustomer ? (
                      <p className="text-xs text-muted-foreground">{v.site_address}</p>
                    ) : null}
                  </div>
                  <StatusBadge status={v.status} />
                </li>
              ))}
            </ul>
          )}
          {data.visits
            .filter((v) => v.type === "installation" && v.status === "completed")
            .map((v) => (
              <div key={`feedback-${v.id}`} className="border-t p-3">
                <JobFeedbackCard subjectType="installation" subjectId={v.id} finished />
              </div>
            ))}
          {!data.can_schedule && data.schedule_blocked_reason && data.visits.length === 0 ? (
            <p className="border-t px-5 py-3 text-xs text-muted-foreground">
              {data.schedule_blocked_reason}
            </p>
          ) : null}
        </>
      )}

      {booking && data ? (
        <ScheduleDialog
          mode="book"
          title={`Book the installation for ${orderNumber}`}
          address="required"
          defaults={{
            siteAddress: data.default_site_address,
            contactPhone: data.default_contact_phone,
          }}
          submit={(input) =>
            visitsApi.schedule({
              ...input,
              order_id: orderId,
              site_address: input.site_address ?? "",
            })
          }
          onClose={() => setBooking(false)}
          onSaved={() => {
            setBooking(false);
            toast.success(
              "Installation visit booked",
              "The customer and the technicians have been notified.",
            );
            onChanged();
          }}
        />
      ) : null}
    </section>
  );
}
