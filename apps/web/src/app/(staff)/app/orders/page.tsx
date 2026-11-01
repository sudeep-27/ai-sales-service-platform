import { Suspense } from "react";
import type { Metadata } from "next";

import { Skeleton } from "@/components/ui/skeleton";
import { OrdersList } from "@/features/orders/components/orders-list";

export const metadata: Metadata = { title: "Orders" };

export default function OrdersPage() {
  // Filters live in the URL (useSearchParams), which needs a Suspense boundary.
  return (
    <Suspense fallback={<Skeleton className="h-96 w-full" />}>
      <OrdersList />
    </Suspense>
  );
}
