/** Knowledge base administration (admins) and search (docs/AI_DESIGN.md §B, ADR-038). */
import { apiRequest } from "@/lib/api/client";

export type DocumentStatus = "approved" | "draft" | "withdrawn";
export type Audience = "customer" | "staff" | "technician";

export interface KnowledgeDocument {
  id: string;
  slug: string;
  title: string;
  doc_type: string;
  category: string;
  audience: Audience;
  version: string;
  status: DocumentStatus;
  approved_by: string | null;
  approved_on: string | null;
  source_path: string | null;
  chunk_count: number;
  updated_at: string;
}

export interface KnowledgeChunk {
  id: string;
  position: number;
  heading: string;
  audience: Audience;
  content: string;
  word_count: number;
}

export interface KnowledgeDocumentDetail extends KnowledgeDocument {
  chunks: KnowledgeChunk[];
}

export interface SearchHit {
  chunk_id: string;
  document_id: string;
  title: string;
  heading: string;
  version: string;
  doc_type: string;
  category: string;
  excerpt: string;
}

const BASE = "/api/v1/knowledge";

export const knowledgeApi = {
  documents: () => apiRequest<KnowledgeDocument[]>(`${BASE}/documents`),
  document: (id: string) =>
    apiRequest<KnowledgeDocumentDetail>(`${BASE}/documents/${encodeURIComponent(id)}`),
  setStatus: (id: string, status: "approved" | "withdrawn") =>
    apiRequest<KnowledgeDocument>(`${BASE}/documents/${encodeURIComponent(id)}/status`, {
      method: "POST",
      json: { status },
    }),
  search: (q: string) =>
    apiRequest<SearchHit[]>(`${BASE}/search?${new URLSearchParams({ q, limit: "5" }).toString()}`),
};
