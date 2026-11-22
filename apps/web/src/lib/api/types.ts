/**
 * API contract types.
 *
 * Temporary hand-written mirror of the backend schemas. Once `packages/api-client`
 * is generated from the FastAPI OpenAPI document (planned in Phase 1), these are
 * replaced by generated types and CI checks they stay in sync.
 */

export interface FieldError {
  field: string;
  message: string;
  code: string | null;
}

/** RFC 9457 Problem Details — the shape of every API error body. */
export interface ProblemDetails {
  type: string;
  title: string;
  status: number;
  code: string;
  detail: string | null;
  errors: FieldError[];
  request_id: string | null;
}

export type CheckStatus = "ok" | "error";

export interface LivenessResponse {
  status: "ok";
  service: string;
  version: string;
  environment: string;
}

export interface ReadinessResponse {
  status: "ready" | "not_ready";
  checks: {
    database: { status: CheckStatus; latency_ms: number | null; detail: string | null };
    migrations: {
      status: CheckStatus;
      current_revision: string | null;
      expected_revision: string | null;
      detail: string | null;
    };
  };
}

// ------------------------------------------------------------------ pagination

export interface OffsetPage<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

// ------------------------------------------------------------------ identity

export type RoleName = "admin" | "sales_executive" | "technician" | "customer";

export interface MeResponse {
  id: string;
  email: string;
  full_name: string;
  role: RoleName;
  permissions: string[];
  customer_id: string | null;
}

// ------------------------------------------------------------------ catalogue

export type SpecType = "number" | "text" | "boolean" | "select";

export interface SpecField {
  key: string;
  label: string;
  type: SpecType;
  unit: string | null;
  options: string[] | null;
  required: boolean;
  filterable: boolean;
}

export type SpecValue = number | string | boolean;

export interface Category {
  id: string;
  name: string;
  slug: string;
  description: string | null;
  spec_schema: SpecField[];
  is_active: boolean;
  sort_order: number;
  product_count: number;
}

export interface ProductImage {
  id: string;
  url: string;
  alt_text: string;
  sort_order: number;
}

export type UnitOfMeasure = "unit" | "set" | "metre";

export interface Product {
  id: string;
  category_id: string;
  sku: string;
  name: string;
  slug: string;
  brand: string | null;
  model: string | null;
  description: string | null;
  specifications: Record<string, SpecValue>;
  unit_of_measure: UnitOfMeasure;
  current_price: string;
  tax_rate: string;
  warranty_months: number;
  installation_required: boolean;
  installation_notes: string | null;
  installation_charge: string;
  low_stock_threshold: number;
  /** Routine maintenance after installation (both set or both null). */
  maintenance_interval_months: number | null;
  maintenance_task: string | null;
  is_stocked: boolean;
  is_published: boolean;
  archived_at: string | null;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface StockSummary {
  on_hand: number;
  reserved: number;
  available: number;
  is_low: boolean;
}

export interface ProductDetail extends Product {
  category: Category;
  images: ProductImage[];
  in_stock: boolean | null;
  stock: StockSummary | null;
}

export interface ProductListItem {
  id: string;
  sku: string;
  name: string;
  slug: string;
  brand: string | null;
  category_id: string;
  category_name: string;
  current_price: string;
  tax_rate: string;
  warranty_months: number;
  installation_required: boolean;
  is_published: boolean;
  archived_at: string | null;
  image: ProductImage | null;
  in_stock: boolean | null;
  available: number | null;
  is_low_stock: boolean | null;
}

export interface PricePoint {
  price: string;
  tax_rate: string;
  effective_from: string;
  changed_by_name: string | null;
}

// ------------------------------------------------------------------ inventory

export interface StockLocation {
  id: string;
  name: string;
  type: "warehouse" | "van";
}

export interface StockLevel {
  product_id: string;
  location_id: string;
  on_hand: number;
  reserved: number;
  available: number;
}

export interface StockRow {
  product_id: string;
  sku: string;
  name: string;
  category_name: string;
  on_hand: number;
  reserved: number;
  available: number;
  low_stock_threshold: number;
  is_low: boolean;
  is_out: boolean;
  locations: StockLevel[];
}

export type MovementType = "receipt" | "adjustment" | "reservation" | "release" | "issue";

export interface StockMovement {
  id: string;
  product_id: string;
  sku: string;
  product_name: string;
  location_id: string;
  location_name: string;
  movement_type: MovementType;
  quantity: number;
  on_hand_after: number;
  reserved_after: number;
  reference_type: string | null;
  reference_id: string | null;
  reason: string | null;
  created_by_name: string | null;
  created_at: string;
}

// ------------------------------------------------------------------ notifications

export interface AppNotification {
  id: string;
  kind: string;
  title: string;
  body: string | null;
  link: string | null;
  entity_type: string | null;
  entity_id: string | null;
  read_at: string | null;
  created_at: string;
}

export interface NotificationList {
  items: AppNotification[];
  unread_count: number;
  /** Notifications matching the filter (all, or unread only). */
  total: number;
}
