import { Suspense } from "react";
import type { Metadata } from "next";

import { Skeleton } from "@/components/ui/skeleton";
import { JobsList } from "@/features/fieldservice/components/jobs-list";

export const metadata: Metadata = { title: "Jobs" };

export default function JobsPage() {
  // Filters live in the URL (useSearchParams), which needs a Suspense boundary.
  return (
    <Suspense fallback={<Skeleton className="h-96 w-full" />}>
      <JobsList />
    </Suspense>
  );
}
