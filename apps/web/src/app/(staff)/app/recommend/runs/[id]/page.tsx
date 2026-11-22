import type { Metadata } from "next";

import { RunDetailPage } from "@/features/recommendations/components/run-detail";

export const metadata: Metadata = { title: "Recommendation" };

export default async function RecommendationRunPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <RunDetailPage id={id} />;
}
