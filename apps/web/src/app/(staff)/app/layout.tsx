import { Suspense } from "react";
import type { Metadata } from "next";

import { AppProviders } from "@/components/app/app-providers";
import { AppShell } from "@/components/app/app-shell";
import { Skeleton } from "@/components/ui/skeleton";
import { RequireSession } from "@/features/session/require-session";

export const metadata: Metadata = {
  title: { default: "Dashboard", template: "%s · Voltline" },
  robots: { index: false },
};

export default function StaffLayout({ children }: { children: React.ReactNode }) {
  return (
    <AppProviders>
      {/* RequireSession reads the URL (for ?next=) and needs a Suspense boundary. */}
      <Suspense fallback={<Skeleton className="m-6 h-96" />}>
        <RequireSession>
          <AppShell>{children}</AppShell>
        </RequireSession>
      </Suspense>
    </AppProviders>
  );
}
