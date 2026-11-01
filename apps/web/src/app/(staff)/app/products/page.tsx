import { Suspense } from "react";
import type { Metadata } from "next";

import { Skeleton } from "@/components/ui/skeleton";
import { ProductsList } from "@/features/catalog/components/products-list";

export const metadata: Metadata = { title: "Products" };

export default function ProductsPage() {
  // Filters live in the URL (useSearchParams), which needs a Suspense boundary.
  return (
    <Suspense fallback={<Skeleton className="h-96 w-full" />}>
      <ProductsList />
    </Suspense>
  );
}
