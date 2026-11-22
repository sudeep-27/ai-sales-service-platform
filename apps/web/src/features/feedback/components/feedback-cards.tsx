"use client";

import { useState } from "react";
import Link from "next/link";

import { Skeleton } from "@/components/ui/skeleton";
import { can } from "@/features/session/roles";
import { useSession } from "@/features/session/session-provider";
import { formatDate } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

import { feedbackApi, type Feedback, type FeedbackSubject } from "../api";
import { FeedbackForm, FeedbackSummary } from "./feedback-form";

/** On a finished job: the customer rates it (once); staff who may read feedback see the
 * rating. Renders nothing for anyone else or while the job is not finished. */
export function JobFeedbackCard({
  subjectType,
  subjectId,
  finished,
}: {
  subjectType: FeedbackSubject;
  subjectId: string;
  finished: boolean;
}) {
  const { user } = useSession();
  const isCustomer = user.role === "customer";
  const visible = finished && (isCustomer || can(user, "feedback:read"));
  const existing = useAsync(
    () => (visible ? feedbackApi.forSubject(subjectType, subjectId) : Promise.resolve(null)),
    [subjectType, subjectId, visible],
  );
  const [saved, setSaved] = useState<Feedback | null>(null);
  if (!visible) return null;
  const feedback = saved ?? existing.data ?? null;
  return (
    <section
      aria-labelledby={`feedback-${subjectId}`}
      className="rounded-lg border bg-card p-5 text-sm"
    >
      <h2 id={`feedback-${subjectId}`} className="text-sm font-semibold">
        {isCustomer ? "Your feedback" : "Customer feedback"}
      </h2>
      <div className="mt-2">
        {existing.status === "loading" && !existing.data ? (
          <Skeleton className="h-12" />
        ) : existing.status === "error" && !saved ? (
          <p className="text-xs text-danger">Feedback could not be loaded.</p>
        ) : feedback ? (
          <FeedbackSummary feedback={feedback} />
        ) : isCustomer ? (
          <FeedbackForm subjectType={subjectType} subjectId={subjectId} onDone={setSaved} />
        ) : (
          <p className="text-muted-foreground">Not rated yet.</p>
        )}
      </div>
    </section>
  );
}

/** Customer dashboard: finished jobs waiting for a rating. */
export function PendingFeedbackCard() {
  const pending = useAsync(() => feedbackApi.pending(), []);
  const [done, setDone] = useState<string[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const items = (pending.data ?? []).filter((p) => !done.includes(p.subject_id));
  if (pending.status !== "success" || items.length === 0) return null;
  return (
    <section
      aria-labelledby="pending-feedback"
      className="mb-6 rounded-lg border bg-card p-5 text-sm"
    >
      <h2 id="pending-feedback" className="text-sm font-semibold">
        Tell us how we did
      </h2>
      <ul className="mt-3 divide-y">
        {items.map((p) => (
          <li key={p.subject_id} className="py-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <Link href={p.link} className="font-medium hover:underline">
                  {p.title}
                </Link>
                <p className="text-xs text-muted-foreground">
                  {p.reference} · finished {formatDate(p.finished_at)}
                </p>
              </div>
              <button
                type="button"
                className="text-sm font-medium text-primary hover:underline"
                aria-expanded={open === p.subject_id}
                onClick={() => setOpen(open === p.subject_id ? null : p.subject_id)}
              >
                {open === p.subject_id ? "Not now" : "Rate it"}
              </button>
            </div>
            {open === p.subject_id ? (
              <div className="mt-3">
                <FeedbackForm
                  subjectType={p.subject_type}
                  subjectId={p.subject_id}
                  onDone={() => {
                    setDone((all) => [...all, p.subject_id]);
                    setOpen(null);
                  }}
                />
              </div>
            ) : null}
          </li>
        ))}
      </ul>
    </section>
  );
}
