"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

import { listNotifications } from "./api";

const POLL_MS = 60_000;

interface NotificationsValue {
  unread: number | null;
  /** Re-read the unread count (after marking notifications read). */
  refresh: () => void;
}

const NotificationsContext = createContext<NotificationsValue | null>(null);

/** Unread count for the header bell, refreshed every minute while the tab is visible. */
export function NotificationsProvider({ children }: { children: React.ReactNode }) {
  const [unread, setUnread] = useState<number | null>(null);
  const [version, setVersion] = useState(0);
  const refresh = useCallback(() => setVersion((v) => v + 1), []);

  useEffect(() => {
    let cancelled = false;
    const load = () => {
      if (document.visibilityState !== "visible") return;
      listNotifications({ unreadOnly: true, limit: 1 }).then(
        (body) => {
          if (!cancelled) setUnread(body.unread_count);
        },
        (error: unknown) => {
          // The bell is non-essential: keep the last known count and log the problem.
          console.warn("Could not refresh notifications.", error);
        },
      );
    };
    load();
    const timer = window.setInterval(load, POLL_MS);
    document.addEventListener("visibilitychange", load);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", load);
    };
  }, [version]);

  const value = useMemo(() => ({ unread, refresh }), [unread, refresh]);
  return <NotificationsContext.Provider value={value}>{children}</NotificationsContext.Provider>;
}

export function useNotifications(): NotificationsValue {
  const value = useContext(NotificationsContext);
  if (!value) throw new Error("useNotifications must be used inside <NotificationsProvider>");
  return value;
}
