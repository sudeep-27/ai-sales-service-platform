/**
 * Data access for leads. UI code depends only on `LeadsRepository`; the implementation
 * talks to the CRM API, which enforces every permission and business rule.
 */
import { ApiError } from "@/lib/api/errors";
import { listCategories } from "@/features/catalog/api";

import { leadsApi, toLead, type LeadSummary } from "./api";
import type {
  ActivityInput,
  Lead,
  LeadBand,
  LeadQuery,
  NewLeadInput,
  Page,
  SalesRep,
  StatusChangeInput,
} from "./types";

export interface LeadListItem {
  lead: Lead;
  score: number;
  band: LeadBand;
}

export interface CategoryOption {
  slug: string;
  name: string;
}

export interface LeadsRepository {
  list(query: LeadQuery): Promise<Page<LeadListItem>>;
  get(id: string): Promise<Lead | null>;
  summary(): Promise<LeadSummary>;
  reps(): Promise<SalesRep[]>;
  categories(): Promise<CategoryOption[]>;
  create(input: NewLeadInput): Promise<Lead>;
  changeStatus(id: string, input: StatusChangeInput): Promise<Lead>;
  assign(id: string, userId: string | null): Promise<Lead>;
  logActivity(id: string, input: ActivityInput): Promise<Lead>;
  /** Called after every successful change so open views can refresh. */
  subscribe(listener: () => void): () => void;
}

export class ApiLeadsRepository implements LeadsRepository {
  private listeners = new Set<() => void>();

  subscribe(listener: () => void): () => void {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  private changed(lead: Lead): Lead {
    this.listeners.forEach((listener) => listener());
    return lead;
  }

  async list(query: LeadQuery): Promise<Page<LeadListItem>> {
    const page = await leadsApi.list(query);
    return {
      items: page.items.map((api) => ({ lead: toLead(api), score: api.score, band: api.band })),
      total: page.total,
      page: page.page,
      pageSize: page.page_size,
    };
  }

  async get(id: string): Promise<Lead | null> {
    try {
      return toLead(await leadsApi.get(id));
    } catch (error) {
      // Not found and not yours look the same on purpose (the API answers 404 for both).
      if (error instanceof ApiError && (error.status === 404 || error.status === 422)) return null;
      throw error;
    }
  }

  summary(): Promise<LeadSummary> {
    return leadsApi.summary();
  }

  reps(): Promise<SalesRep[]> {
    return leadsApi.assignees();
  }

  async categories(): Promise<CategoryOption[]> {
    return (await listCategories()).map((c) => ({ slug: c.slug, name: c.name }));
  }

  async create(input: NewLeadInput): Promise<Lead> {
    return this.changed(toLead(await leadsApi.create(input)));
  }

  async changeStatus(id: string, input: StatusChangeInput): Promise<Lead> {
    return this.changed(toLead(await leadsApi.changeStatus(id, input)));
  }

  async assign(id: string, userId: string | null): Promise<Lead> {
    return this.changed(toLead(await leadsApi.assign(id, userId)));
  }

  async logActivity(id: string, input: ActivityInput): Promise<Lead> {
    return this.changed(toLead(await leadsApi.logActivity(id, input)));
  }
}
