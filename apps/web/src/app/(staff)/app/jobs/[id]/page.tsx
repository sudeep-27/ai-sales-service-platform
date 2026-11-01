import type { Metadata } from "next";

import { JobDetailPage } from "@/features/fieldservice/components/job-detail";

export const metadata: Metadata = { title: "Job" };

export default async function JobPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <JobDetailPage id={id} />;
}
