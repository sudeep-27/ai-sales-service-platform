import { apiRequest } from "@/lib/api/client";
import type {
  MovementType,
  OffsetPage,
  StockLevel,
  StockLocation,
  StockMovement,
  StockRow,
} from "@/lib/api/types";

import type { MovementQuery, StockQuery } from "./query";

export function listStock(query: StockQuery): Promise<OffsetPage<StockRow>> {
  const params = new URLSearchParams({
    status: query.status,
    sort: query.sort,
    page: String(query.page),
    page_size: String(query.pageSize),
  });
  if (query.q.trim()) params.set("q", query.q.trim());
  return apiRequest(`/api/v1/inventory/stock?${params.toString()}`);
}

export function countLowStock(): Promise<number> {
  return apiRequest<OffsetPage<StockRow>>("/api/v1/inventory/stock?status=low&page_size=1").then(
    (p) => p.total,
  );
}

export function listMovements(query: MovementQuery): Promise<OffsetPage<StockMovement>> {
  const params = new URLSearchParams({
    page: String(query.page),
    page_size: String(query.pageSize),
  });
  if (query.productId) params.set("product_id", query.productId);
  if (query.type !== "all") params.set("movement_type", query.type);
  return apiRequest(`/api/v1/inventory/movements?${params.toString()}`);
}

export function listLocations(): Promise<StockLocation[]> {
  return apiRequest("/api/v1/inventory/locations");
}

export interface StockChange {
  product_id: string;
  location_id: string;
  quantity: number;
  reason: string | null;
}

export function receiveStock(change: StockChange): Promise<StockLevel> {
  return apiRequest("/api/v1/inventory/receipts", { method: "POST", json: change });
}

export function adjustStock(change: StockChange): Promise<StockLevel> {
  return apiRequest("/api/v1/inventory/adjustments", { method: "POST", json: change });
}

export const MOVEMENT_LABELS: Record<MovementType, string> = {
  receipt: "Received",
  adjustment: "Adjusted",
  reservation: "Reserved for order",
  release: "Reservation released",
  issue: "Issued to job",
};
