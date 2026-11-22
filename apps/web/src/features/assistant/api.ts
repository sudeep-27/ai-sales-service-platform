/**
 * Product and service assistant (docs/AI_DESIGN.md §B). The server decides everything:
 * which tools run, what the user may see, and whether an AI answer is shown at all.
 * Product cards and prices come from the catalogue, never from the AI's text.
 */
import { apiRequest } from "@/lib/api/client";

/** ai: AI answer · search: AI off, search results · safety: fixed safety reply ·
 * fallback: AI failed, search results · blocked: AI answer withheld (unverifiable details). */
export type ReplyMode = "ai" | "search" | "safety" | "fallback" | "blocked";
export type CardAvailability = "in_stock" | "low_stock" | "out_of_stock" | "available";
export type ActionStatus = "pending" | "confirmed" | "cancelled" | "expired";

export interface ProductCard {
  id: string;
  sku: string;
  name: string;
  brand: string | null;
  category: string;
  category_name: string;
  price: string;
  tax_rate: string;
  installation_required: boolean;
  installation_charge: string;
  warranty_months: number;
  availability: CardAvailability;
  /** Staff only. */
  available_units: number | null;
  highlights: string[];
}

export interface SourceRef {
  id: string;
  title: string;
  heading: string;
  version: string;
  excerpt: string;
}

export interface LinkRef {
  label: string;
  href: string;
}

export interface AssistantAction {
  id: string;
  kind: string;
  summary: string;
  status: ActionStatus;
  expires_at: string;
  reference: string | null;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  mode: ReplyMode | null;
  notice: string | null;
  products: ProductCard[];
  sources: SourceRef[];
  follow_ups: string[];
  links: LinkRef[];
  action: AssistantAction | null;
  created_at: string;
}

export interface Conversation {
  id: string;
  title: string;
  message_count: number;
  created_at: string;
  updated_at: string;
}

export interface ConversationDetail extends Conversation {
  messages: ChatMessage[];
}

export interface Exchange {
  conversation: Conversation;
  user_message: ChatMessage;
  reply: ChatMessage;
}

export interface AssistantStatus {
  mode: "ai" | "search";
  reason: string | null;
  model: string | null;
  max_message_chars: number;
  tools: string[];
}

/** An answer can take a while (the model may look things up several times). */
const SEND_TIMEOUT_MS = 60_000;

export const assistantApi = {
  status: () => apiRequest<AssistantStatus>("/api/v1/assistant/status"),
  conversations: () => apiRequest<Conversation[]>("/api/v1/assistant/conversations"),
  conversation: (id: string) =>
    apiRequest<ConversationDetail>(`/api/v1/assistant/conversations/${id}`),
  send: (content: string, conversationId: string | null) =>
    apiRequest<Exchange>(
      conversationId
        ? `/api/v1/assistant/conversations/${conversationId}/messages`
        : "/api/v1/assistant/conversations",
      { method: "POST", json: { content }, timeoutMs: SEND_TIMEOUT_MS },
    ),
  remove: (id: string) =>
    apiRequest<void>(`/api/v1/assistant/conversations/${id}`, { method: "DELETE" }),
  confirm: (actionId: string) =>
    apiRequest<AssistantAction>(`/api/v1/assistant/actions/${actionId}/confirm`, {
      method: "POST",
    }),
  cancel: (actionId: string) =>
    apiRequest<AssistantAction>(`/api/v1/assistant/actions/${actionId}/cancel`, { method: "POST" }),
};
