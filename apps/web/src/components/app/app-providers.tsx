"use client";

import { ToastProvider } from "@/components/feedback/toaster";
import { LeadsProvider } from "@/features/leads/leads-provider";
import { SessionProvider } from "@/features/session/session-provider";

export function AppProviders({ children }: { children: React.ReactNode }) {
  return (
    <SessionProvider>
      <ToastProvider>
        <LeadsProvider>{children}</LeadsProvider>
      </ToastProvider>
    </SessionProvider>
  );
}
