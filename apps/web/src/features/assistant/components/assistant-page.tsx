"use client";

import { useEffect, useRef, useState } from "react";
import { Bot, Info, MessageSquarePlus, SendHorizontal, Trash2 } from "lucide-react";

import { PageHeader } from "@/components/app/page-header";
import { ErrorState } from "@/components/feedback/states";
import { useToast } from "@/components/feedback/toaster";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Label, Textarea } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useSession } from "@/features/session/session-provider";
import { ApiError } from "@/lib/api/errors";
import { formatDateTime } from "@/lib/format";
import { useAsync } from "@/lib/use-async";
import { useNow } from "@/lib/use-now";
import { cn } from "@/lib/utils";

import { assistantApi, type AssistantAction, type ChatMessage } from "../api";
import {
  appendExchange,
  checkMessage,
  pendingMessage,
  replaceAction,
  suggestedPrompts,
} from "../chat-model";
import { AssistantReply } from "./assistant-reply";

const crumbs = [{ label: "Dashboard", href: "/app" }, { label: "Assistant" }];

export function AssistantPage() {
  const { user } = useSession();
  const toast = useToast();
  const now = useNow();
  const status = useAsync(() => assistantApi.status(), []);
  const conversations = useAsync(() => assistantApi.conversations(), []);
  const [selected, setSelected] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [loadingConversation, setLoadingConversation] = useState(false);
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);
  const max = status.data?.max_message_chars ?? 1000;
  const check = checkMessage(text, max);

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: "end" });
  }, [messages.length, sending]);

  const open = async (id: string) => {
    setSelected(id);
    setError(null);
    setLoadingConversation(true);
    try {
      const detail = await assistantApi.conversation(id);
      setMessages(detail.messages);
    } catch (e) {
      setError(e instanceof Error ? e.message : "The conversation could not be loaded.");
      setMessages([]);
    } finally {
      setLoadingConversation(false);
    }
  };

  const startNew = () => {
    setSelected(null);
    setMessages([]);
    setError(null);
    setText("");
  };

  const send = async (content: string) => {
    const message = content.trim();
    if (!message || sending || !checkMessage(message, max).ok) return;
    setSending(true);
    setError(null);
    setMessages((all) => [...all, pendingMessage(message, new Date())]);
    setText("");
    try {
      const exchange = await assistantApi.send(message, selected);
      setMessages((all) => appendExchange(all, exchange));
      setSelected(exchange.conversation.id);
      conversations.reload();
    } catch (e) {
      setMessages((all) => all.filter((m) => !m.id.startsWith("pending-")));
      setText(message);
      setError(
        e instanceof ApiError && e.status === 429
          ? "You're sending messages quickly. Please wait a little and try again."
          : e instanceof Error
            ? e.message
            : "The message could not be sent.",
      );
    } finally {
      setSending(false);
    }
  };

  const updateAction = (action: AssistantAction) =>
    setMessages((all) => replaceAction(all, action));

  const remove = async () => {
    if (!selected) return;
    try {
      await assistantApi.remove(selected);
      toast.success("Conversation deleted");
      startNew();
      conversations.reload();
    } catch (e) {
      toast.error("Not deleted", e instanceof Error ? e.message : undefined);
    } finally {
      setConfirmDelete(false);
    }
  };

  return (
    <>
      <PageHeader
        title="Assistant"
        description="Ask about products, prices, recommendations, warranty, installation and service tickets. Answers are checked against our catalogue and approved documents."
        breadcrumbs={crumbs}
        actions={
          <Button variant="outline" onClick={startNew} disabled={sending}>
            <MessageSquarePlus aria-hidden /> New conversation
          </Button>
        }
      />

      {status.data?.mode === "search" ? (
        <div
          role="status"
          className="mb-4 flex items-start gap-2 rounded-lg border border-warning/30 bg-warning-subtle p-3 text-sm"
        >
          <Info aria-hidden className="mt-0.5 size-4 shrink-0 text-warning" />
          <p>
            <span className="font-medium">AI answers are unavailable.</span> {status.data.reason}{" "}
            You will see matching products and approved documents instead.
          </p>
        </div>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-[16rem_1fr]">
        <aside aria-label="Conversations" className="rounded-lg border bg-card p-2">
          <p className="px-2 py-1 text-xs font-medium tracking-wide text-muted-foreground uppercase">
            Your conversations
          </p>
          {conversations.status === "error" && !conversations.data ? (
            <p className="px-2 py-2 text-sm text-danger">Could not load conversations.</p>
          ) : !conversations.data ? (
            <Skeleton className="m-2 h-20" />
          ) : conversations.data.length === 0 ? (
            <p className="px-2 py-2 text-sm text-muted-foreground">No conversations yet.</p>
          ) : (
            <ul className="space-y-1">
              {conversations.data.map((c) => (
                <li key={c.id}>
                  <button
                    type="button"
                    onClick={() => void open(c.id)}
                    aria-current={c.id === selected ? "true" : undefined}
                    className={cn(
                      "w-full rounded-md px-2 py-1.5 text-left text-sm hover:bg-accent",
                      c.id === selected && "bg-accent font-medium",
                    )}
                  >
                    <span className="line-clamp-2">{c.title}</span>
                    <span className="block text-xs text-muted-foreground">
                      {formatDateTime(c.updated_at)}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </aside>

        <section
          aria-label="Chat"
          className="flex min-h-[32rem] flex-col rounded-lg border bg-card"
        >
          <div className="flex items-center justify-between gap-2 border-b px-4 py-2">
            <p className="flex items-center gap-2 text-sm text-muted-foreground">
              <Bot aria-hidden className="size-4" />
              {status.data?.mode === "ai"
                ? "AI assistant · answers can be wrong; check before you decide"
                : "Search assistant"}
            </p>
            {selected ? (
              <Button
                variant="ghost"
                size="sm"
                onClick={() => setConfirmDelete(true)}
                disabled={sending}
              >
                <Trash2 aria-hidden /> Delete
              </Button>
            ) : null}
          </div>

          <div
            className="flex-1 space-y-4 overflow-y-auto p-4"
            aria-live="polite"
            aria-busy={sending || loadingConversation}
          >
            {loadingConversation ? (
              <Skeleton className="h-32" />
            ) : messages.length === 0 ? (
              <div className="mx-auto max-w-md space-y-3 py-8 text-center">
                <p className="font-medium">How can I help?</p>
                <p className="text-sm text-muted-foreground">
                  Prices, stock and warranty come from our records. For anything I can&apos;t verify
                  I&apos;ll say so.
                </p>
                <div className="flex flex-col gap-2">
                  {suggestedPrompts(user.role).map((prompt) => (
                    <Button
                      key={prompt}
                      variant="outline"
                      className="h-auto py-2 text-left whitespace-normal"
                      onClick={() => void send(prompt)}
                    >
                      {prompt}
                    </Button>
                  ))}
                </div>
              </div>
            ) : (
              messages.map((m) =>
                m.role === "user" ? (
                  <div key={m.id} className="flex justify-end">
                    <p className="max-w-[80%] rounded-lg bg-primary px-3 py-2 text-sm whitespace-pre-wrap text-primary-foreground">
                      {m.content}
                    </p>
                  </div>
                ) : (
                  <AssistantReply
                    key={m.id}
                    message={m}
                    now={now}
                    isCustomer={user.role === "customer"}
                    onFollowUp={(q) => void send(q)}
                    onActionChange={updateAction}
                    busy={sending}
                  />
                ),
              )
            )}
            {sending ? (
              <div className="flex items-center gap-2 text-sm text-muted-foreground" role="status">
                <Bot aria-hidden className="size-4 animate-pulse" /> Looking that up…
              </div>
            ) : null}
            <div ref={endRef} />
          </div>

          {error ? (
            <div className="px-4">
              <ErrorState title="Not sent" description={error} className="py-3" />
            </div>
          ) : null}

          <form
            className="space-y-1 border-t p-3"
            onSubmit={(e) => {
              e.preventDefault();
              void send(text);
            }}
          >
            <Label htmlFor="assistant-message" className="sr-only">
              Your message
            </Label>
            <div className="flex items-end gap-2">
              <Textarea
                id="assistant-message"
                rows={2}
                value={text}
                placeholder="Ask about a product, a price, your ticket…"
                aria-invalid={check.reason ? true : undefined}
                aria-describedby="assistant-count"
                onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    void send(text);
                  }
                }}
              />
              <Button type="submit" disabled={!check.ok || sending} aria-label="Send">
                <SendHorizontal aria-hidden />
              </Button>
            </div>
            <p
              id="assistant-count"
              className={cn("text-xs text-muted-foreground", check.reason && "text-danger")}
            >
              {check.reason ??
                `${check.remaining} characters left · Enter to send, Shift+Enter for a new line`}
            </p>
          </form>
        </section>
      </div>

      <Dialog
        open={confirmDelete}
        onOpenChange={setConfirmDelete}
        title="Delete this conversation?"
        description="Its messages are deleted. An enquiry you already sent stays with our sales team."
        footer={
          <>
            <Button variant="ghost" onClick={() => setConfirmDelete(false)}>
              Keep
            </Button>
            <Button variant="destructive" onClick={() => void remove()}>
              Delete
            </Button>
          </>
        }
      />
    </>
  );
}
