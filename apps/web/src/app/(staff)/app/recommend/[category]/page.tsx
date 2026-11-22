import { Suspense } from "react";
import type { Metadata } from "next";

import { Skeleton } from "@/components/ui/skeleton";
import { QuestionnairePage } from "@/features/recommendations/components/questionnaire-form";

export const metadata: Metadata = { title: "Recommendation questions" };

export default async function RecommendCategoryPage({
  params,
}: {
  params: Promise<{ category: string }>;
}) {
  const { category } = await params;
  return (
    <Suspense fallback={<Skeleton className="h-96 w-full" />}>
      <QuestionnairePage category={category} />
    </Suspense>
  );
}
