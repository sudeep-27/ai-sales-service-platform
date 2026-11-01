import { Suspense } from "react";
import type { Metadata } from "next";

import { Skeleton } from "@/components/ui/skeleton";
import { InventoryPage } from "@/features/inventory/components/inventory-page";

export const metadata: Metadata = { title: "Inventory" };

export default function Page() {
  return (
    <Suspense fallback={<Skeleton className="h-96 w-full" />}>
      <InventoryPage />
    </Suspense>
  );
}
