import { apiRequest } from "@/lib/api/client";
import type { AppNotification, NotificationList } from "@/lib/api/types";

export function listNotifications(options: { unreadOnly?: boolean; limit?: number } = {}): Promise<NotificationList> {
  const params = new URLSearchParams();
  if (options.unreadOnly) params.set("unread_only", "true");
  if (options.limit) params.set("limit", String(options.limit));
  const qs = params.toString();
  return apiRequest<NotificationList>(`/api/v1/notifications${qs ? `?${qs}` : ""}`);
}

export function markRead(id: string): Promise<AppNotification> {
  return apiRequest<AppNotification>(`/api/v1/notifications/${encodeURIComponent(id)}/read`, { method: "POST" });
}

export function markAllRead(): Promise<{ updated: number }> {
  return apiRequest<{ updated: number }>("/api/v1/notifications/read-all", { method: "POST" });
}

/** Notification links are app-relative paths (the database rejects anything else). */
export function safeLink(link: string | null): string | null {
  return link && /^\/app(?:[/?#]|$)/.test(link) && !link.startsWith("//") ? link : null;
}
