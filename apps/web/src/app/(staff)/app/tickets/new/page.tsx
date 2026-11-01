import { Suspense } from "react";
import type { Metadata } from "next";

import { Skeleton } from "@/components/ui/skeleton";
import { NewTicketPage } from "@/features/support/components/ticket-new";

export const metadata: Metadata = { title: "New ticket" };

export default function NewTicket() {
  // The product to report on comes from the URL (?asset=), which needs a Suspense boundary.
  return (
    <Suspense fallback={<Skeleton className="h-96 w-full" />}>
      <NewTicketPage />
    </Suspense>
  );
}
