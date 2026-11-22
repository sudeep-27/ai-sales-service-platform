/** Pure helpers for the assistant page (no React, no fetch), tested in assistant.test.ts. */
import type { Role } from "@/features/session/roles";

import type {
  ActionStatus,
  AssistantAction,
  CardAvailability,
  ChatMessage,
  Exchange,
  ReplyMode,
} from "./api";

export const MODE_LABELS: Record<ReplyMode, string> = {
  ai: "AI answer",
  search: "Search results",
  safety: "Safety guidance",
  fallback: "Search results",
  blocked: "Verified details only",
};

/** Badge tone per mode; AI answers are labelled as such so nobody mistakes them for staff. */
export const MODE_TONES: Record<ReplyMode, "info" | "neutral" | "warning" | "danger"> = {
  ai: "info",
  search: "neutral",
  safety: "danger",
  fallback: "warning",
  blocked: "warning",
};

export const AVAILABILITY_TEXT: Record<CardAvailability, string> = {
  in_stock: "In stock",
  low_stock: "Low stock",
  out_of_stock: "Out of stock",
  available: "Available to order",
};

export function availabilityLabel(availability: CardAvailability, units: number | null): string {
  const label = AVAILABILITY_TEXT[availability];
  return units !== null && availability !== "available" ? `${label} · ${units} units` : label;
}

export function warrantyText(months: number): string {
  if (months <= 0) return "No warranty listed";
  if (months % 12 === 0) {
    const years = months / 12;
    return `${years} year${years === 1 ? "" : "s"} warranty`;
  }
  return `${months} months warranty`;
}

export const ACTION_STATUS_TEXT: Record<ActionStatus, string> = {
  pending: "Waiting for your confirmation",
  confirmed: "Sent to our sales team",
  cancelled: "Cancelled",
  expired: "Expired — ask the assistant to prepare it again",
};

export function actionText(action: AssistantAction, now: Date): string {
  if (action.status === "confirmed" && action.reference) {
    return `${ACTION_STATUS_TEXT.confirmed} (reference ${action.reference})`;
  }
  if (action.status === "pending" && new Date(action.expires_at).getTime() <= now.getTime()) {
    return ACTION_STATUS_TEXT.expired;
  }
  return ACTION_STATUS_TEXT[action.status];
}

/** A pending action can be confirmed until it expires (the server checks again). */
export function canConfirm(action: AssistantAction, now: Date): boolean {
  return action.status === "pending" && new Date(action.expires_at).getTime() > now.getTime();
}

export function replaceAction(messages: ChatMessage[], action: AssistantAction): ChatMessage[] {
  return messages.map((m) => (m.action?.id === action.id ? { ...m, action } : m));
}

export interface ComposerCheck {
  ok: boolean;
  reason: string | null;
  remaining: number;
}

export function checkMessage(text: string, max: number): ComposerCheck {
  const trimmed = text.trim();
  const remaining = max - text.length;
  if (!trimmed) return { ok: false, reason: null, remaining };
  if (remaining < 0)
    return { ok: false, reason: `Shorten your message by ${-remaining} characters.`, remaining };
  return { ok: true, reason: null, remaining };
}

/** Add an exchange to the shown messages, dropping the optimistic copy of the user's text. */
export function appendExchange(messages: ChatMessage[], exchange: Exchange): ChatMessage[] {
  const kept = messages.filter((m) => !m.id.startsWith("pending-"));
  return [...kept, exchange.user_message, exchange.reply];
}

export function pendingMessage(content: string, now: Date): ChatMessage {
  return {
    id: `pending-${now.getTime()}`,
    role: "user",
    content,
    mode: null,
    notice: null,
    products: [],
    sources: [],
    follow_ups: [],
    links: [],
    action: null,
    created_at: now.toISOString(),
  };
}

const PROMPTS: Record<Role, string[]> = {
  customer: [
    "Which solar system suits a 3 BHK with a ₹3,000 monthly bill?",
    "What does the warranty cover?",
    "What's the status of my service ticket?",
  ],
  sales_executive: [
    "Compare the 3 kW and 5 kW solar kits",
    "Which CCTV kits are in stock for 4 outdoor cameras?",
    "What is our installation process?",
  ],
  admin: [
    "Which purifiers suit hard borewell water?",
    "Price for two 3 kW solar kits",
    "What does the warranty not cover?",
  ],
  technician: [
    "Checks for low solar generation",
    "A CCTV camera is offline — what should I check?",
    "Show my open tickets",
  ],
};

export function suggestedPrompts(role: Role): string[] {
  return PROMPTS[role];
}
