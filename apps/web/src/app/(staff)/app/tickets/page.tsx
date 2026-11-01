import { Suspense } from "react";
import type { Metadata } from "next";

import { Skeleton } from "@/components/ui/skeleton";
import { TicketsList } from "@/features/support/components/tickets-list";

export const metadata: Metadata = { title: "Service tickets" };

export default function TicketsPage() {
  // Filters live in the URL (useSearchParams), which needs a Suspense boundary.
  return (
    <Suspense fallback={<Skeleton className="h-96 w-full" />}>
      <TicketsList />
    </Suspense>
  );
}
