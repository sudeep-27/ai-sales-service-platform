"use client";

import { useState } from "react";
import { Search } from "lucide-react";

import { PageHeader } from "@/components/app/page-header";
import { AccessDenied, EmptyState, ErrorState } from "@/components/feedback/states";
import { useToast } from "@/components/feedback/toaster";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { can } from "@/features/session/roles";
import { useSession } from "@/features/session/session-provider";
import { formatDate } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

import {
  knowledgeApi,
  type KnowledgeDocument,
  type KnowledgeDocumentDetail,
  type SearchHit,
} from "../api";
import {
  AUDIENCE_LABELS,
  STATUS_LABELS,
  STATUS_TONES,
  canSearch,
  documentSummary,
  nextStatus,
} from "../knowledge-model";

const crumbs = [{ label: "Dashboard", href: "/app" }, { label: "Knowledge base" }];

export function KnowledgePage() {
  const { user } = useSession();
  const docs = useAsync(() => knowledgeApi.documents(), []);
  if (!can(user, "knowledge:manage")) {
    return (
      <>
        <PageHeader title="Knowledge base" breadcrumbs={crumbs} />
        <div className="rounded-lg border bg-card">
          <AccessDenied description="The knowledge base is managed by admins." />
        </div>
      </>
    );
  }
  return (
    <>
      <PageHeader
        title="Knowledge base"
        description="Approved documents the assistant and the ticket guidance search. Only approved documents are used; withdrawing one removes it from answers at once."
        breadcrumbs={crumbs}
      />
      <div className="grid gap-6 lg:grid-cols-[1fr_22rem]">
        <section aria-label="Documents" className="space-y-3">
          {docs.status === "error" && !docs.data ? (
            <ErrorState description={docs.error?.message} onRetry={docs.reload} />
          ) : !docs.data ? (
            <Skeleton className="h-64" />
          ) : docs.data.length === 0 ? (
            <div className="rounded-lg border bg-card">
              <EmptyState
                title="No documents loaded"
                description="Run `uv run python -m app.scripts.knowledge_ingest` in apps/api to load the approved documents."
              />
            </div>
          ) : (
            <>
              <p className="text-sm text-muted-foreground">{documentSummary(docs.data)}</p>
              <ul className="space-y-3">
                {docs.data.map((d) => (
                  <li key={d.id}>
                    <DocumentRow doc={d} onChanged={docs.reload} />
                  </li>
                ))}
              </ul>
            </>
          )}
        </section>
        <SearchPanel />
      </div>
    </>
  );
}

function DocumentRow({ doc, onChanged }: { doc: KnowledgeDocument; onChanged: () => void }) {
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [detail, setDetail] = useState<KnowledgeDocumentDetail | null>(null);
  const [busy, setBusy] = useState(false);
  const target = nextStatus(doc);

  const toggle = async () => {
    const next = !open;
    setOpen(next);
    if (next && !detail) {
      try {
        setDetail(await knowledgeApi.document(doc.id));
      } catch (e) {
        toast.error("Could not load the passages", e instanceof Error ? e.message : undefined);
      }
    }
  };

  const change = async () => {
    setBusy(true);
    try {
      await knowledgeApi.setStatus(doc.id, target);
      toast.success(target === "withdrawn" ? "Document withdrawn" : "Document approved");
      onChanged();
    } catch (e) {
      toast.error("Not changed", e instanceof Error ? e.message : undefined);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="rounded-lg border bg-card p-4 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <p className="font-medium">{doc.title}</p>
          <p className="text-xs text-muted-foreground">
            {doc.category} · {doc.doc_type.replace("_", " ")} · version {doc.version} ·{" "}
            {doc.chunk_count} passages
            {doc.approved_by
              ? ` · approved by ${doc.approved_by} on ${formatDate(doc.approved_on)}`
              : ""}
          </p>
          <div className="flex flex-wrap gap-1">
            <Badge variant={STATUS_TONES[doc.status]}>{STATUS_LABELS[doc.status]}</Badge>
            <Badge variant="outline">{AUDIENCE_LABELS[doc.audience]}</Badge>
          </div>
        </div>
        <div className="flex gap-2">
          <Button variant="ghost" size="sm" onClick={() => void toggle()} aria-expanded={open}>
            {open ? "Hide passages" : "Show passages"}
          </Button>
          <Button
            variant={target === "withdrawn" ? "outline" : "default"}
            size="sm"
            disabled={busy}
            onClick={() => void change()}
          >
            {target === "withdrawn" ? "Withdraw" : "Approve"}
          </Button>
        </div>
      </div>
      {open ? (
        detail ? (
          <ol className="mt-3 space-y-2 border-t pt-3">
            {detail.chunks.map((c) => (
              <li key={c.id}>
                <p className="text-xs font-medium">
                  {c.position}. {c.heading}{" "}
                  {c.audience !== "customer" ? (
                    <Badge variant="info">{AUDIENCE_LABELS[c.audience]}</Badge>
                  ) : null}
                </p>
                <p className="text-xs whitespace-pre-line text-muted-foreground">{c.content}</p>
              </li>
            ))}
          </ol>
        ) : (
          <Skeleton className="mt-3 h-16" />
        )
      ) : null}
    </div>
  );
}

function SearchPanel() {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const run = async () => {
    if (!canSearch(q)) return;
    setError(null);
    try {
      setHits(await knowledgeApi.search(q.trim()));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Search failed.");
    }
  };
  return (
    <section aria-labelledby="try-search" className="h-fit rounded-lg border bg-card p-4 text-sm">
      <h2 id="try-search" className="font-semibold">
        Try a search
      </h2>
      <p className="mt-1 text-xs text-muted-foreground">
        See which passages the assistant would find (as an admin you also see staff and technician
        passages).
      </p>
      <form
        className="mt-3 flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          void run();
        }}
      >
        <Label htmlFor="kb-q" className="sr-only">
          Question
        </Label>
        <Input
          id="kb-q"
          value={q}
          maxLength={200}
          placeholder="e.g. water leaking from purifier"
          onChange={(e) => setQ(e.target.value)}
        />
        <Button type="submit" size="icon" aria-label="Search" disabled={!canSearch(q)}>
          <Search aria-hidden />
        </Button>
      </form>
      {error ? <p className="mt-2 text-xs text-danger">{error}</p> : null}
      {hits ? (
        hits.length === 0 ? (
          <p className="mt-3 text-xs text-muted-foreground">
            No approved passage matches. The assistant would say so.
          </p>
        ) : (
          <ol className="mt-3 space-y-2">
            {hits.map((h) => (
              <li key={h.chunk_id}>
                <p className="text-xs font-medium">{h.heading}</p>
                <p className="text-xs text-muted-foreground">{h.excerpt}</p>
              </li>
            ))}
          </ol>
        )
      ) : null}
    </section>
  );
}
