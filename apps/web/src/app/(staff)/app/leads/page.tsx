import { Suspense } from "react";
import type { Metadata } from "next";

import { Skeleton } from "@/components/ui/skeleton";
import { LeadsList } from "@/features/leads/components/leads-list";

export const metadata: Metadata = { title: "Leads" };

export default function LeadsPage() {
  // LeadsList reads filters from the URL (useSearchParams), which needs a Suspense boundary.
  return (
    <Suspense fallback={<Skeleton className="h-96 w-full" />}>
      <LeadsList />
    </Suspense>
  );
}
