import type { Metadata } from "next";

import { QuotationPrint } from "@/features/quotations/components/quotation-print";

export const metadata: Metadata = { title: "Print quotation" };

export default async function PrintQuotationPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <QuotationPrint id={id} />;
}
