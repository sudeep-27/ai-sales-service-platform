import { Suspense } from "react";
import type { Metadata } from "next";

import { Skeleton } from "@/components/ui/skeleton";
import { QuotationsList } from "@/features/quotations/components/quotations-list";

export const metadata: Metadata = { title: "Quotations" };

export default function QuotationsPage() {
  // Filters live in the URL (useSearchParams), which needs a Suspense boundary.
  return (
    <Suspense fallback={<Skeleton className="h-96 w-full" />}>
      <QuotationsList />
    </Suspense>
  );
}
