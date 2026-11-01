import type { Metadata } from "next";

import { EditQuotation } from "@/features/quotations/components/quotation-form";

export const metadata: Metadata = { title: "Edit quotation" };

export default async function EditQuotationPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <EditQuotation id={id} />;
}
