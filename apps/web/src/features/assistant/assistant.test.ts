import { describe, expect, it } from "vitest";

import { navForUser } from "@/components/app/nav-config";
import type { SessionUser } from "@/features/session/roles";

import type { AssistantAction, ChatMessage, Exchange } from "./api";
import {
  MODE_LABELS,
  actionText,
  appendExchange,
  availabilityLabel,
  canConfirm,
  checkMessage,
  pendingMessage,
  replaceAction,
  suggestedPrompts,
  warrantyText,
} from "./chat-model";

const NOW = new Date("2026-11-05T10:00:00Z");

function message(overrides: Partial<ChatMessage> = {}): ChatMessage {
  return {
    id: "m1",
    role: "assistant",
    content: "Hello",
    mode: "ai",
    notice: null,
    products: [],
    sources: [],
    follow_ups: [],
    links: [],
    action: null,
    created_at: NOW.toISOString(),
    ...overrides,
  };
}

const action: AssistantAction = {
  id: "a1",
  kind: "quote_request",
  summary: "Quotation enquiry · Solar",
  status: "pending",
  expires_at: "2026-11-05T10:30:00Z",
  reference: null,
};

describe("composer", () => {
  it("accepts text within the limit", () => {
    expect(checkMessage("hello", 10)).toEqual({ ok: true, reason: null, remaining: 5 });
  });
  it("rejects blank and over-long messages", () => {
    expect(checkMessage("   ", 10).ok).toBe(false);
    expect(checkMessage("   ", 10).reason).toBeNull();
    const long = checkMessage("x".repeat(12), 10);
    expect(long.ok).toBe(false);
    expect(long.reason).toBe("Shorten your message by 2 characters.");
  });
});

describe("messages", () => {
  it("replaces the optimistic copy with the server's exchange", () => {
    const pending = pendingMessage("hi", NOW);
    expect(pending.id.startsWith("pending-")).toBe(true);
    const exchange: Exchange = {
      conversation: {
        id: "c1",
        title: "hi",
        message_count: 2,
        created_at: NOW.toISOString(),
        updated_at: NOW.toISOString(),
      },
      user_message: message({ id: "u1", role: "user", content: "hi", mode: null }),
      reply: message({ id: "r1" }),
    };
    const shown = appendExchange([message({ id: "old" }), pending], exchange);
    expect(shown.map((m) => m.id)).toEqual(["old", "u1", "r1"]);
  });

  it("updates an action wherever it is shown", () => {
    const shown = [message({ id: "r1", action }), message({ id: "r2" })];
    const confirmed = { ...action, status: "confirmed" as const, reference: "LD-2026-00001" };
    const updated = replaceAction(shown, confirmed);
    expect(updated[0]?.action?.status).toBe("confirmed");
    expect(updated[1]?.action).toBeNull();
  });
});

describe("actions", () => {
  it("can be confirmed only while pending and not expired", () => {
    expect(canConfirm(action, NOW)).toBe(true);
    expect(canConfirm(action, new Date("2026-11-05T11:00:00Z"))).toBe(false);
    expect(canConfirm({ ...action, status: "cancelled" }, NOW)).toBe(false);
  });
  it("describes each state", () => {
    expect(actionText({ ...action, status: "confirmed", reference: "LD-2026-00007" }, NOW)).toBe(
      "Sent to our sales team (reference LD-2026-00007)",
    );
    expect(actionText(action, new Date("2026-11-05T11:00:00Z"))).toMatch(/^Expired/);
    expect(actionText({ ...action, status: "cancelled" }, NOW)).toBe("Cancelled");
  });
});

describe("product cards", () => {
  it("availability shows units only when the server sent them", () => {
    expect(availabilityLabel("in_stock", null)).toBe("In stock");
    expect(availabilityLabel("low_stock", 2)).toBe("Low stock · 2 units");
    expect(availabilityLabel("available", null)).toBe("Available to order");
  });
  it("warranty in years or months", () => {
    expect(warrantyText(60)).toBe("5 years warranty");
    expect(warrantyText(12)).toBe("1 year warranty");
    expect(warrantyText(18)).toBe("18 months warranty");
    expect(warrantyText(0)).toBe("No warranty listed");
  });
});

describe("labels and navigation", () => {
  it("labels every reply mode, AI answers included", () => {
    expect(MODE_LABELS.ai).toBe("AI answer");
    expect(MODE_LABELS.blocked).toBe("Verified details only");
  });

  it("offers prompts per role", () => {
    expect(suggestedPrompts("customer")[2]).toMatch(/ticket/);
    expect(suggestedPrompts("technician")).toHaveLength(3);
  });

  it("shows the Assistant to users with the permission", () => {
    const user = (permissions: string[]): SessionUser => ({
      id: "u",
      name: "U",
      email: "u@example.com",
      role: "customer",
      permissions: new Set(permissions),
      customerId: "c",
    });
    const has = (u: SessionUser) =>
      navForUser(u).some((section) => section.items.some((item) => item.href === "/app/assistant"));
    expect(has(user(["assistant:use"]))).toBe(true);
    expect(has(user([]))).toBe(false);
  });
});
