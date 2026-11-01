import type { Metadata } from "next";

import { TicketDetailPage } from "@/features/support/components/ticket-detail";

export const metadata: Metadata = { title: "Service ticket" };

export default async function TicketPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <TicketDetailPage id={id} />;
}
