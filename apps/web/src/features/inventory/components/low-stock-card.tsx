"use client";

import { PackageMinus } from "lucide-react";

import { KpiCard } from "@/components/data/kpi-card";
import { formatNumber } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

import { countLowStock } from "../api";

/** Live count of products at or below their low-stock alert level. */
export function LowStockCard() {
  const count = useAsync(() => countLowStock(), []);
  const value =
    count.status === "error"
      ? "—"
      : count.data === undefined
        ? undefined
        : formatNumber(count.data);
  return (
    <KpiCard
      label="Low-stock products"
      value={value}
      detail={count.status === "error" ? "Could not load stock" : "Live from inventory"}
      tone={count.data ? "attention" : "default"}
      icon={PackageMinus}
      href="/app/inventory?status=low"
      linkLabel="Review"
    />
  );
}
