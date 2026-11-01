import { Suspense } from "react";
import type { Metadata } from "next";

import { Skeleton } from "@/components/ui/skeleton";
import { AssetsList } from "@/features/fieldservice/components/assets-list";

export const metadata: Metadata = { title: "Installed products" };

export default function AssetsPage() {
  // Filters live in the URL (useSearchParams), which needs a Suspense boundary.
  return (
    <Suspense fallback={<Skeleton className="h-96 w-full" />}>
      <AssetsList />
    </Suspense>
  );
}
