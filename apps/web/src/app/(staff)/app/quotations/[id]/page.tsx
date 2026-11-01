import type { Metadata } from "next";

import { QuotationDetailPage } from "@/features/quotations/components/quotation-detail";

export const metadata: Metadata = { title: "Quotation" };

export default async function QuotationPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <QuotationDetailPage id={id} />;
}
