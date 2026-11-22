/** Pure helpers for the knowledge base page (tested in knowledge.test.ts). */
import type { Audience, DocumentStatus, KnowledgeDocument } from "./api";

export const STATUS_LABELS: Record<DocumentStatus, string> = {
  approved: "Approved",
  draft: "Draft",
  withdrawn: "Withdrawn",
};

export const STATUS_TONES: Record<DocumentStatus, "success" | "neutral" | "warning"> = {
  approved: "success",
  draft: "neutral",
  withdrawn: "warning",
};

export const AUDIENCE_LABELS: Record<Audience, string> = {
  customer: "Everyone",
  staff: "Staff only",
  technician: "Technicians and admins",
};

/** The one status change an admin can make: withdraw an approved document, or approve
 * a withdrawn or draft one. */
export function nextStatus(doc: Pick<KnowledgeDocument, "status">): "approved" | "withdrawn" {
  return doc.status === "approved" ? "withdrawn" : "approved";
}

export function canSearch(text: string): boolean {
  return text.trim().length >= 2 && text.trim().length <= 200;
}

export function documentSummary(docs: KnowledgeDocument[]): string {
  const approved = docs.filter((d) => d.status === "approved").length;
  const passages = docs
    .filter((d) => d.status === "approved")
    .reduce((n, d) => n + d.chunk_count, 0);
  return `${approved} of ${docs.length} documents approved · ${passages} searchable passages`;
}
