"use client";

import Link from "next/link";
import { Bell } from "lucide-react";

import { useNotifications } from "./notifications-store";

export function NotificationsBell() {
  const { unread } = useNotifications();
  const label =
    unread === null
      ? "Notifications"
      : unread === 0
        ? "Notifications, none unread"
        : `Notifications, ${unread} unread`;
  return (
    <Link
      href="/app/notifications"
      className="relative rounded-md p-2 text-muted-foreground hover:bg-accent hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring"
    >
      <Bell aria-hidden className="size-5" />
      <span className="sr-only">{label}</span>
      {unread ? (
        <span
          aria-hidden
          className="tabular absolute top-0.5 right-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-danger px-1 text-[10px] font-semibold text-white"
        >
          {unread > 9 ? "9+" : unread}
        </span>
      ) : null}
    </Link>
  );
}
