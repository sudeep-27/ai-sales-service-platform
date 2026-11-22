"use client";

import { useState } from "react";
import Link from "next/link";
import { BookOpen, ShieldAlert, TriangleAlert } from "lucide-react";

import { useToast } from "@/components/feedback/toaster";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { formatMoney } from "@/lib/format";

import { assistantApi, type AssistantAction, type ChatMessage, type ProductCard } from "../api";
import {
  MODE_LABELS,
  MODE_TONES,
  actionText,
  availabilityLabel,
  canConfirm,
  warrantyText,
} from "../chat-model";

interface ReplyProps {
  message: ChatMessage;
  now: Date;
  isCustomer: boolean;
  busy: boolean;
  onFollowUp: (question: string) => void;
  onActionChange: (action: AssistantAction) => void;
}

export function AssistantReply({
  message,
  now,
  isCustomer,
  busy,
  onFollowUp,
  onActionChange,
}: ReplyProps) {
  const mode = message.mode ?? "ai";
  return (
    <article className="max-w-[90%] space-y-3" aria-label={MODE_LABELS[mode]}>
      <div className="space-y-2 rounded-lg border bg-background px-3 py-2">
        <Badge variant={MODE_TONES[mode]}>
          {mode === "safety" ? <ShieldAlert aria-hidden /> : null}
          {MODE_LABELS[mode]}
        </Badge>
        <p className="text-sm whitespace-pre-wrap">{message.content}</p>
        {message.notice ? (
          <p className="flex gap-2 rounded-md bg-warning-subtle px-2 py-1.5 text-xs">
            <TriangleAlert aria-hidden className="mt-0.5 size-3.5 shrink-0 text-warning" />
            {message.notice}
          </p>
        ) : null}
      </div>

      {message.products.length > 0 ? (
        <ul className="grid gap-2 sm:grid-cols-2" aria-label="Products from the catalogue">
          {message.products.map((p) => (
            <li key={p.id}>
              <ProductTile product={p} linkToProduct={!isCustomer} />
            </li>
          ))}
        </ul>
      ) : null}

      {message.action ? (
        <ActionCard action={message.action} now={now} busy={busy} onChange={onActionChange} />
      ) : null}

      {message.sources.length > 0 ? (
        <details className="rounded-lg border bg-background px-3 py-2 text-sm">
          <summary className="flex cursor-pointer items-center gap-2 font-medium">
            <BookOpen aria-hidden className="size-4" /> Sources ({message.sources.length})
          </summary>
          <ul className="mt-2 space-y-2">
            {message.sources.map((s) => (
              <li key={s.id}>
                <p className="font-medium">
                  {s.heading}{" "}
                  <span className="text-xs font-normal text-muted-foreground">
                    · version {s.version}
                  </span>
                </p>
                <p className="text-xs text-muted-foreground">{s.excerpt}</p>
              </li>
            ))}
          </ul>
        </details>
      ) : null}

      {message.links.length > 0 || message.follow_ups.length > 0 ? (
        <div className="flex flex-wrap gap-2">
          {message.links.map((l) => (
            <Button key={l.href} asChild variant="outline" size="sm">
              <Link href={l.href}>{l.label}</Link>
            </Button>
          ))}
          {message.follow_ups.map((q) => (
            <Button
              key={q}
              variant="secondary"
              size="sm"
              className="h-auto py-1 text-left whitespace-normal"
              disabled={busy}
              onClick={() => onFollowUp(q)}
            >
              {q}
            </Button>
          ))}
        </div>
      ) : null}
    </article>
  );
}

function ProductTile({ product, linkToProduct }: { product: ProductCard; linkToProduct: boolean }) {
  const name = linkToProduct ? (
    <Link href={`/app/products/${product.id}`} className="hover:underline">
      {product.name}
    </Link>
  ) : (
    product.name
  );
  return (
    <div className="h-full space-y-1 rounded-lg border bg-background p-3 text-sm">
      <p className="font-medium">{name}</p>
      <p className="text-xs text-muted-foreground">
        {product.sku}
        {product.brand ? ` · ${product.brand}` : ""} · {product.category_name}
      </p>
      <p>
        <span className="font-semibold tabular-nums">{formatMoney(product.price)}</span>{" "}
        <span className="text-xs text-muted-foreground">+ GST {Number(product.tax_rate)}%</span>
      </p>
      {product.installation_required ? (
        <p className="text-xs text-muted-foreground">
          Installation{" "}
          {Number(product.installation_charge) > 0
            ? formatMoney(product.installation_charge)
            : "quoted after survey"}
        </p>
      ) : null}
      <p className="text-xs">
        {availabilityLabel(product.availability, product.available_units)} ·{" "}
        {warrantyText(product.warranty_months)}
      </p>
      {product.highlights.length > 0 ? (
        <ul className="list-disc pl-4 text-xs text-muted-foreground">
          {product.highlights.map((h) => (
            <li key={h}>{h}</li>
          ))}
        </ul>
      ) : null}
      <p className="text-[11px] text-muted-foreground">
        Indicative price from the catalogue; final price in your quotation.
      </p>
    </div>
  );
}

function ActionCard({
  action,
  now,
  busy,
  onChange,
}: {
  action: AssistantAction;
  now: Date;
  busy: boolean;
  onChange: (action: AssistantAction) => void;
}) {
  const toast = useToast();
  const [working, setWorking] = useState(false);
  const run = async (which: "confirm" | "cancel") => {
    setWorking(true);
    try {
      const updated = await (which === "confirm"
        ? assistantApi.confirm(action.id)
        : assistantApi.cancel(action.id));
      onChange(updated);
      if (which === "confirm") toast.success("Enquiry sent", "Our sales team will contact you.");
    } catch (e) {
      toast.error(
        which === "confirm" ? "Not sent" : "Not cancelled",
        e instanceof Error ? e.message : undefined,
      );
    } finally {
      setWorking(false);
    }
  };
  const open = canConfirm(action, now);
  return (
    <div className="space-y-2 rounded-lg border border-primary/30 bg-background p-3 text-sm">
      <p className="font-medium">Quotation enquiry</p>
      <p className="text-muted-foreground">{action.summary}</p>
      <p className="text-xs" aria-live="polite">
        {open ? "Nothing is sent until you press Confirm." : actionText(action, now)}
      </p>
      {open ? (
        <div className="flex gap-2">
          <Button size="sm" disabled={working || busy} onClick={() => void run("confirm")}>
            Confirm and send
          </Button>
          <Button
            size="sm"
            variant="ghost"
            disabled={working || busy}
            onClick={() => void run("cancel")}
          >
            Cancel
          </Button>
        </div>
      ) : null}
    </div>
  );
}
