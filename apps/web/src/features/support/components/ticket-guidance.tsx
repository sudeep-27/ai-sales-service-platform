"use client";

import { useState } from "react";
import { BookOpen, ClipboardCopy, ShieldAlert, Wrench } from "lucide-react";

import { useToast } from "@/components/feedback/toaster";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDate } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

import { ticketsApi, type GuidancePassage } from "../api";
import { sectionTitle, splitPassages } from "../guidance-model";
import { CATEGORY_LABELS } from "../query";

/** Approved troubleshooting for this ticket. The server decides what each reader may see:
 * customers never receive technician checks, and a possible hazard gives them only the
 * safety notice. */
export function TicketGuidanceCard({
  ticketId,
  refreshKey,
}: {
  ticketId: string;
  refreshKey: number;
}) {
  const guidance = useAsync(() => ticketsApi.guidance(ticketId), [ticketId, refreshKey]);
  const data = guidance.data;
  const { general, technical } = splitPassages(data?.passages ?? []);
  return (
    <section aria-labelledby="guidance-heading" className="rounded-lg border bg-card p-5 text-sm">
      <h2 id="guidance-heading" className="flex items-center gap-2 text-sm font-semibold">
        <BookOpen aria-hidden className="size-4" /> Troubleshooting guidance
      </h2>
      {guidance.status === "error" && !data ? (
        <p className="mt-2 text-xs text-danger">Guidance could not be loaded.</p>
      ) : !data ? (
        <Skeleton className="mt-3 h-16" />
      ) : (
        <>
          {data.notice ? (
            <p
              role="alert"
              className="mt-3 flex gap-2 rounded-md border border-danger/30 bg-danger-subtle px-3 py-2"
            >
              <ShieldAlert aria-hidden className="mt-0.5 size-4 shrink-0 text-danger" />
              {data.notice}
            </p>
          ) : null}
          {data.passages.length === 0 ? (
            <p className="mt-2 text-muted-foreground">
              No approved guide covers this yet. Our team will help.
            </p>
          ) : (
            <>
              <PassageList passages={general} />
              {technical.length > 0 ? (
                <>
                  <p className="mt-4 flex items-center gap-1 text-xs font-medium tracking-wide text-muted-foreground uppercase">
                    <Wrench aria-hidden className="size-3" /> For technicians
                  </p>
                  <PassageList passages={technical} />
                </>
              ) : null}
            </>
          )}
          <p className="mt-3 text-xs text-muted-foreground">{data.note}</p>
        </>
      )}
    </section>
  );
}

function PassageList({ passages }: { passages: GuidancePassage[] }) {
  if (passages.length === 0) return null;
  return (
    <ul className="mt-2 space-y-2">
      {passages.map((p) => (
        <li key={p.source_id}>
          <details>
            <summary className="cursor-pointer font-medium">{sectionTitle(p.heading)}</summary>
            <p className="mt-1 text-xs whitespace-pre-line">{p.content}</p>
            <p className="mt-1 text-[11px] text-muted-foreground">
              {p.title} · version {p.version}
            </p>
          </details>
        </li>
      ))}
    </ul>
  );
}

/** Summary for whoever works the ticket, assembled by the server from the records (no AI). */
export function TechnicianBriefCard({
  ticketId,
  refreshKey,
}: {
  ticketId: string;
  refreshKey: number;
}) {
  const toast = useToast();
  const brief = useAsync(() => ticketsApi.brief(ticketId), [ticketId, refreshKey]);
  const [copied, setCopied] = useState(false);
  const b = brief.data;
  const copy = async () => {
    if (!b) return;
    try {
      await navigator.clipboard.writeText(b.text);
      setCopied(true);
    } catch {
      toast.error("Could not copy", "Select the text and copy it instead.");
    }
  };
  return (
    <section aria-labelledby="brief-heading" className="rounded-lg border bg-card p-5 text-sm">
      <div className="flex items-center justify-between gap-2">
        <h2 id="brief-heading" className="text-sm font-semibold">
          Technician brief
        </h2>
        {b ? (
          <Button variant="ghost" size="sm" onClick={() => void copy()}>
            <ClipboardCopy aria-hidden /> {copied ? "Copied" : "Copy"}
          </Button>
        ) : null}
      </div>
      {brief.status === "error" && !b ? (
        <p className="mt-2 text-xs text-danger">The brief could not be loaded.</p>
      ) : !b ? (
        <Skeleton className="mt-3 h-24" />
      ) : (
        <div className="mt-2 space-y-2">
          <p className="font-medium">{b.problem}</p>
          {b.safety_note ? (
            <p
              role="alert"
              className="rounded-md border border-danger/30 bg-danger-subtle px-3 py-2 text-xs"
            >
              {b.safety_note}
            </p>
          ) : null}
          <p className="text-xs">
            <span className="font-medium">Priority: </span>
            {b.priority_reason}
          </p>
          <p className="text-xs">
            <span className="font-medium">Warranty: </span>
            {b.warranty}
          </p>
          {b.previous_tickets.length > 0 ? (
            <div className="text-xs">
              <p className="font-medium">Earlier tickets on this product</p>
              <ul className="mt-1 space-y-1">
                {b.previous_tickets.map((p) => (
                  <li key={p.ticket_number}>
                    {p.ticket_number} · {CATEGORY_LABELS[p.category]} · {p.status.replace("_", " ")}{" "}
                    · {formatDate(p.created_at)}
                    {p.resolution_notes ? (
                      <span className="block text-muted-foreground">{p.resolution_notes}</span>
                    ) : null}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          {b.checks.length > 0 ? (
            <div className="text-xs">
              <p className="font-medium">Checks from the approved guides</p>
              <ul className="mt-1 flex flex-wrap gap-1">
                {b.checks.map((c) => (
                  <li key={c.source_id}>
                    <Badge variant={c.for_technicians ? "info" : "neutral"}>
                      {sectionTitle(c.heading)}
                    </Badge>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          <p className="text-[11px] text-muted-foreground">
            Built from the ticket, product and approved documents (no AI).
          </p>
        </div>
      )}
    </section>
  );
}
