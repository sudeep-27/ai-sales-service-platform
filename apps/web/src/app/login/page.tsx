import { Suspense } from "react";
import type { Metadata } from "next";

import { BrandLink } from "@/components/app/brand";
import { Skeleton } from "@/components/ui/skeleton";
import { LoginForm } from "@/features/session/login-form";
import { SessionProvider } from "@/features/session/session-provider";

export const metadata: Metadata = { title: "Sign in", robots: { index: false } };

export default function LoginPage() {
  return (
    <div className="flex min-h-dvh flex-col bg-background">
      <header className="border-b bg-card">
        <div className="mx-auto flex h-14 max-w-6xl items-center px-4 sm:px-6">
          <BrandLink />
        </div>
      </header>
      <main id="main" className="flex flex-1 items-start justify-center px-4 py-12 sm:items-center">
        <div className="w-full max-w-sm space-y-6 rounded-xl border bg-card p-6 shadow-sm">
          <div className="space-y-1">
            <h1 className="text-xl font-semibold tracking-tight">Sign in</h1>
            <p className="text-sm text-muted-foreground">
              Staff and customers use the same sign-in.
            </p>
          </div>
          <SessionProvider>
            <Suspense fallback={<Skeleton className="h-56 w-full" />}>
              <LoginForm />
            </Suspense>
          </SessionProvider>
        </div>
      </main>
    </div>
  );
}
