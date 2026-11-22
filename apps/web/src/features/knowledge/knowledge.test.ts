import { describe, expect, it } from "vitest";

import { navForUser } from "@/components/app/nav-config";
import type { SessionUser } from "@/features/session/roles";

import type { KnowledgeDocument } from "./api";
import { AUDIENCE_LABELS, canSearch, documentSummary, nextStatus } from "./knowledge-model";

function doc(overrides: Partial<KnowledgeDocument>): KnowledgeDocument {
  return {
    id: "d",
    slug: "warranty-policy",
    title: "Warranty policy",
    doc_type: "warranty",
    category: "general",
    audience: "customer",
    version: "2026.11",
    status: "approved",
    approved_by: "Ops",
    approved_on: "2026-11-01",
    source_path: "warranty-policy.md",
    chunk_count: 5,
    updated_at: "2026-11-01T00:00:00Z",
    ...overrides,
  };
}

describe("knowledge base", () => {
  it("offers the one possible status change", () => {
    expect(nextStatus(doc({ status: "approved" }))).toBe("withdrawn");
    expect(nextStatus(doc({ status: "withdrawn" }))).toBe("approved");
    expect(nextStatus(doc({ status: "draft" }))).toBe("approved");
  });

  it("counts only approved passages as searchable", () => {
    expect(documentSummary([doc({}), doc({ id: "x", status: "withdrawn", chunk_count: 9 })])).toBe(
      "1 of 2 documents approved · 5 searchable passages",
    );
  });

  it("checks the search text length", () => {
    expect(canSearch(" a ")).toBe(false);
    expect(canSearch("leak")).toBe(true);
    expect(canSearch("x".repeat(201))).toBe(false);
  });

  it("names audiences plainly", () => {
    expect(AUDIENCE_LABELS.technician).toBe("Technicians and admins");
  });

  it("shows the page to admins only", () => {
    const user = (role: SessionUser["role"], permissions: string[]): SessionUser => ({
      id: "u",
      name: "U",
      email: "u@example.com",
      role,
      permissions: new Set(permissions),
      customerId: null,
    });
    const has = (u: SessionUser) =>
      navForUser(u).some((section) => section.items.some((item) => item.href === "/app/knowledge"));
    expect(has(user("admin", ["knowledge:manage"]))).toBe(true);
    expect(has(user("sales_executive", ["assistant:use"]))).toBe(false);
  });
});
