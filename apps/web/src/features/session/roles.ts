/**
 * Roles and permissions as reported by the API (`/auth/me`). The server enforces every
 * rule; these checks only decide what the UI offers (docs/SECURITY.md §3).
 */
import type { MeResponse, RoleName } from "@/lib/api/types";

export const ROLES = [
  "admin",
  "sales_executive",
  "technician",
  "customer",
] as const satisfies readonly RoleName[];
export type Role = RoleName;

export const ROLE_LABELS: Record<Role, string> = {
  admin: "Admin",
  sales_executive: "Sales executive",
  technician: "Technician",
  customer: "Customer",
};

/** Server permission codes (app/identity/permissions.py). */
export type ServerPermission =
  | "user:manage"
  | "audit:read"
  | "catalog:manage"
  | "inventory:read"
  | "inventory:manage"
  | "customer:read"
  | "customer:write"
  | "lead:read"
  | "lead:write"
  | "lead:assign"
  | "quotation:read"
  | "quotation:write"
  | "quotation:approve"
  | "quotation:decide"
  | "order:read"
  | "order:write"
  | "order:cancel"
  | "payment:write"
  | "payment:void"
  | "appointment:read"
  | "appointment:write"
  | "appointment:work"
  | "asset:read"
  | "ticket:read"
  | "ticket:create"
  | "ticket:assign"
  | "ticket:work"
  | "recommendation:run"
  | "report:read"
  | "assistant:use"
  | "knowledge:manage"
  | "feedback:submit"
  | "feedback:read";

/** UI-only capabilities derived from the role (no server data behind them). */
type UiPermission = "dashboard:sales";
export type Permission = ServerPermission | UiPermission;

const UI_PERMISSIONS: Record<Role, readonly UiPermission[]> = {
  admin: ["dashboard:sales"],
  sales_executive: ["dashboard:sales"],
  technician: [],
  customer: [],
};

export interface SessionUser {
  id: string;
  name: string;
  email: string;
  role: Role;
  permissions: ReadonlySet<string>;
  customerId: string | null;
}

export function toSessionUser(me: MeResponse): SessionUser {
  return {
    id: me.id,
    name: me.full_name,
    email: me.email,
    role: me.role,
    permissions: new Set(me.permissions),
    customerId: me.customer_id,
  };
}

export function can(user: SessionUser, permission: Permission): boolean {
  if (user.permissions.has(permission)) return true;
  return (UI_PERMISSIONS[user.role] as readonly string[]).includes(permission);
}

export function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("");
}
