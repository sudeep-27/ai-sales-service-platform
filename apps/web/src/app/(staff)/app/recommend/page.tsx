import { Suspense } from "react";
import type { Metadata } from "next";

import { Skeleton } from "@/components/ui/skeleton";
import { RecommendHome } from "@/features/recommendations/components/recommend-home";

export const metadata: Metadata = { title: "Recommendations" };

export default function RecommendPage() {
  // The lead or customer to recommend for comes from the URL, which needs a Suspense boundary.
  return (
    <Suspense fallback={<Skeleton className="h-96 w-full" />}>
      <RecommendHome />
    </Suspense>
  );
}
