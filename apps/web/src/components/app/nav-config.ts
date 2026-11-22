import {
  BookOpen,
  Bot,
  CalendarClock,
  ChartColumn,
  Bell,
  Boxes,
  ClipboardList,
  FileText,
  LayoutDashboard,
  type LucideIcon,
  Package,
  ShieldCheck,
  ShoppingCart,
  Sparkles,
  Tags,
  Users,
  Wrench,
} from "lucide-react";

import { can, type Permission, type Role, type SessionUser } from "@/features/session/roles";

export interface NavItem {
  label: string;
  href: string;
  icon: LucideIcon;
  roles: readonly Role[];
  /** Optional permission the user must also hold (checked against the server's list). */
  permission?: Permission;
}

export interface NavSection {
  label: string;
  items: NavItem[];
}

const STAFF: readonly Role[] = ["admin", "sales_executive"];

export const NAV_SECTIONS: NavSection[] = [
  {
    label: "Overview",
    items: [
      {
        label: "Dashboard",
        href: "/app",
        icon: LayoutDashboard,
        roles: ["admin", "sales_executive", "technician", "customer"],
      },
      {
        label: "Assistant",
        href: "/app/assistant",
        icon: Bot,
        roles: ["admin", "sales_executive", "technician", "customer"],
        permission: "assistant:use",
      },
    ],
  },
  {
    label: "Sales",
    items: [
      {
        label: "Recommendations",
        href: "/app/recommend",
        icon: Sparkles,
        roles: [...STAFF, "customer"],
        permission: "recommendation:run",
      },
      { label: "Leads", href: "/app/leads", icon: Users, roles: STAFF },
      {
        label: "Quotations",
        href: "/app/quotations",
        icon: FileText,
        roles: [...STAFF, "customer"],
        permission: "quotation:read",
      },
      {
        label: "Orders",
        href: "/app/orders",
        icon: ShoppingCart,
        roles: [...STAFF, "customer"],
        permission: "order:read",
      },
    ],
  },
  {
    label: "Catalogue",
    items: [
      { label: "Products", href: "/app/products", icon: Package, roles: [...STAFF, "technician"] },
      {
        label: "Categories",
        href: "/app/categories",
        icon: Tags,
        roles: ["admin"],
        permission: "catalog:manage",
      },
      {
        label: "Inventory",
        href: "/app/inventory",
        icon: Boxes,
        roles: [...STAFF, "technician"],
        permission: "inventory:read",
      },
      {
        label: "Knowledge base",
        href: "/app/knowledge",
        icon: BookOpen,
        roles: ["admin"],
        permission: "knowledge:manage",
      },
    ],
  },
  {
    label: "Service",
    items: [
      {
        label: "Jobs",
        href: "/app/jobs",
        icon: Wrench,
        roles: [...STAFF, "technician"],
        permission: "appointment:read",
      },
      {
        label: "Installed products",
        href: "/app/assets",
        icon: ShieldCheck,
        roles: [...STAFF, "customer"],
        permission: "asset:read",
      },
      {
        label: "Service tickets",
        href: "/app/tickets",
        icon: ClipboardList,
        roles: ["admin", "sales_executive", "technician", "customer"],
        permission: "ticket:read",
      },
      {
        label: "Maintenance",
        href: "/app/maintenance",
        icon: CalendarClock,
        roles: STAFF,
        permission: "appointment:write",
      },
    ],
  },
  {
    label: "Insights",
    items: [
      {
        label: "Reports",
        href: "/app/reports",
        icon: ChartColumn,
        roles: ["admin"],
        permission: "report:read",
      },
    ],
  },
  {
    label: "Account",
    items: [
      {
        label: "Notifications",
        href: "/app/notifications",
        icon: Bell,
        roles: ["admin", "sales_executive", "technician", "customer"],
      },
    ],
  },
];

export function navForUser(user: SessionUser): NavSection[] {
  return NAV_SECTIONS.map((section) => ({
    ...section,
    items: section.items.filter(
      (item) => item.roles.includes(user.role) && (!item.permission || can(user, item.permission)),
    ),
  })).filter((section) => section.items.length > 0);
}

export function isActive(pathname: string, href: string): boolean {
  return href === "/app"
    ? pathname === "/app"
    : pathname === href || pathname.startsWith(`${href}/`);
}
