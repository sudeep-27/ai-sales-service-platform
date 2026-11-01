import { Badge } from "@/components/ui/badge";
import { formatNumber } from "@/lib/format";

interface StockBadgeProps {
  inStock: boolean | null;
  available?: number | null;
  isLow?: boolean | null;
}

/** Availability with text (never colour alone). Staff see the number; others in/out. */
export function StockBadge({ inStock, available, isLow }: StockBadgeProps) {
  if (inStock === null) return <Badge variant="neutral">Service</Badge>;
  if (!inStock) return <Badge variant="danger">Out of stock</Badge>;
  if (available !== undefined && available !== null) {
    return (
      <Badge variant={isLow ? "warning" : "success"}>
        {isLow ? "Low · " : ""}
        {formatNumber(available)} available
      </Badge>
    );
  }
  return <Badge variant="success">In stock</Badge>;
}
