import { Suspense } from "react";
import type { Metadata } from "next";

import { Skeleton } from "@/components/ui/skeleton";
import { NewQuotation } from "@/features/quotations/components/quotation-form";

export const metadata: Metadata = { title: "New quotation" };

export default function NewQuotationPage() {
  // ?lead= / ?customer= pre-fill the form (useSearchParams needs a Suspense boundary).
  return (
    <Suspense fallback={<Skeleton className="h-96 w-full" />}>
      <NewQuotation />
    </Suspense>
  );
}
