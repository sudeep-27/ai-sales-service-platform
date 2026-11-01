import { Suspense } from "react";
import type { Metadata } from "next";

import { Skeleton } from "@/components/ui/skeleton";
import { ReportsPage } from "@/features/reports/components/reports-page";

export const metadata: Metadata = { title: "Reports" };

export default function Page() {
  // The period lives in the URL (useSearchParams), which needs a Suspense boundary.
  return (
    <Suspense fallback={<Skeleton className="h-96 w-full" />}>
      <ReportsPage />
    </Suspense>
  );
}
