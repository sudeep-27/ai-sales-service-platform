import type { Metadata } from "next";

import { AssetDetailPage } from "@/features/fieldservice/components/asset-detail";

export const metadata: Metadata = { title: "Installed product" };

export default async function AssetPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <AssetDetailPage id={id} />;
}
