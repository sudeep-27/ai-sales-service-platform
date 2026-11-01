import type { Metadata } from "next";

import { OrderPrint } from "@/features/orders/components/order-print";

export const metadata: Metadata = { title: "Order statement" };

export default async function OrderPrintPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <OrderPrint id={id} />;
}
