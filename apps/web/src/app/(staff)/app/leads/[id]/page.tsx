import type { Metadata } from "next";

import { LeadDetail } from "@/features/leads/components/lead-detail";

export const metadata: Metadata = { title: "Lead" };

export default async function LeadDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <LeadDetail id={id} />;
}
