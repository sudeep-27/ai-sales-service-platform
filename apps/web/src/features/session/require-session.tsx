"use client";

import { useEffect } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";

import { ErrorState } from "@/components/feedback/states";
import { Skeleton } from "@/components/ui/skeleton";

import { loginUrl } from "./redirect";
import { useSessionState } from "./session-provider";

/**
 * Renders the app only for signed-in users and sends everyone else to /login.
 * This is a convenience for the UI; the API independently rejects unauthenticated calls.
 */
export function RequireSession({ children }: { children: React.ReactNode }) {
  const { state, refresh } = useSessionState();
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();

  const anonymousReason = state.status === "anonymous" ? state.reason : null;
  useEffect(() => {
    if (anonymousReason === "signed_out") {
      router.replace("/login?signed_out=1");
    } else if (anonymousReason === "no_session" || anonymousReason === "expired") {
      const query = searchParams.toString();
      const url = loginUrl(query ? `${pathname}?${query}` : pathname);
      router.replace(
        anonymousReason === "expired" ? `${url}${url.includes("?") ? "&" : "?"}expired=1` : url,
      );
    }
  }, [anonymousReason, pathname, searchParams, router]);

  if (state.status === "authenticated") return <>{children}</>;
  if (state.status === "error") {
    return (
      <div className="mx-auto max-w-md p-6">
        <div className="rounded-lg border bg-card">
          <ErrorState
            title="Could not check your session"
            description={state.error.detail ?? state.error.title}
            onRetry={() => void refresh()}
          />
        </div>
      </div>
    );
  }
  return (
    <div className="flex min-h-dvh items-center justify-center p-6" aria-busy="true">
      <span className="sr-only">Loading your workspace…</span>
      <div className="w-full max-w-md space-y-3">
        <Skeleton className="h-8 w-40" />
        <Skeleton className="h-24 w-full" />
      </div>
    </div>
  );
}
