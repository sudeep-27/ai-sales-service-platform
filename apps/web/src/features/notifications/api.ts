import { apiRequest } from "@/lib/api/client";
import type { AppNotification, NotificationList } from "@/lib/api/types";

export function listNotifications(
  options: { unreadOnly?: boolean; limit?: number; offset?: number } = {},
): Promise<NotificationList> {
  const params = new URLSearchParams();
  if (options.unreadOnly) params.set("unread_only", "true");
  if (options.limit) params.set("limit", String(options.limit));
  if (options.offset) params.set("offset", String(options.offset));
  const qs = params.toString();
  return apiRequest<NotificationList>(`/api/v1/notifications${qs ? `?${qs}` : ""}`);
}

export function markRead(id: string): Promise<AppNotification> {
  return apiRequest<AppNotification>(`/api/v1/notifications/${encodeURIComponent(id)}/read`, {
    method: "POST",
  });
}

export function markAllRead(): Promise<{ updated: number }> {
  return apiRequest<{ updated: number }>("/api/v1/notifications/read-all", { method: "POST" });
}

/** Notification links are app-relative paths (the database rejects anything else). */
export function safeLink(link: string | null): string | null {
  return link && /^\/app(?:[/?#]|$)/.test(link) && !link.startsWith("//") ? link : null;
}

export type NotificationGroup = "stock" | "sales" | "service" | "feedback" | "other";

/** Which area a notification belongs to (chooses its icon). Unknown kinds are "other". */
export function notificationGroup(kind: string): NotificationGroup {
  if (kind === "low_stock" || kind === "order_stock_reserved") return "stock";
  if (kind === "feedback_low") return "feedback";
  if (/^(lead_|quotation_|quote_|payment_|order_)/.test(kind)) return "sales";
  if (/^(visit_|installation_|job_|ticket_)/.test(kind)) return "service";
  return "other";
}
