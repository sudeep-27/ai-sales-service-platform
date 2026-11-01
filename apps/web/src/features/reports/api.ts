/**
 * Business reports (admins). Every figure is computed by the server from the records
 * (docs/API.md, Reports); the page only formats and draws them.
 */
import { apiRequest } from "@/lib/api/client";

export interface MonthSales {
  month: string;
  label: string;
  orders: number;
  booked: string;
  collected: string;
}

export interface AmountRow {
  key: string;
  label: string;
  count: number;
  amount: string;
}

export interface ProductRow {
  product_id: string;
  sku: string;
  name: string;
  quantity: string;
  amount: string;
}

export interface SalesReport {
  orders: number;
  booked: string;
  average_order_value: string | null;
  collected: string;
  payments: number;
  cancelled_orders: number;
  cancelled_value: string;
  outstanding: string;
  orders_with_balance: number;
  monthly: MonthSales[];
  by_category: AmountRow[];
  by_salesperson: AmountRow[];
  top_products: ProductRow[];
}

export interface SourceRow {
  source: string;
  label: string;
  created: number;
  won: number;
  lost: number;
  conversion_rate: number | null;
}

export interface PipelineRow {
  status: string;
  label: string;
  count: number;
  estimated_value: string;
}

export interface LeadsReport {
  created: number;
  quoted: number;
  won: number;
  lost: number;
  still_open: number;
  conversion_rate: number | null;
  win_rate: number | null;
  average_days_to_win: number | null;
  by_source: SourceRow[];
  pipeline: PipelineRow[];
}

export interface MonthTickets {
  month: string;
  label: string;
  raised: number;
  resolved: number;
}

export interface PriorityRow {
  priority: string;
  label: string;
  resolved: number;
  average_hours: number | null;
  sla_met: number;
  sla_missed: number;
}

export interface CountRow {
  key: string;
  label: string;
  count: number;
}

export interface TriageReport {
  triaged: number;
  by_ai: number;
  agrees_with_final_category: number;
  agreement_rate: number | null;
  applied: number;
  hazards_flagged: number;
}

export interface ServiceReport {
  raised: number;
  resolved: number;
  still_open: number;
  sla_met: number;
  sla_missed: number;
  sla_met_rate: number | null;
  average_resolution_hours: number | null;
  open_past_due: number;
  monthly: MonthTickets[];
  by_priority: PriorityRow[];
  by_category: CountRow[];
  triage: TriageReport;
}

export interface TechnicianRow {
  technician_id: string;
  name: string;
  completed: number;
  needs_revisit: number;
  upcoming: number;
  booked_hours: number;
  revisit_rate: number | null;
  open_tickets: number;
}

export interface CategoryRuns {
  category: string;
  label: string;
  runs: number;
  quote_requests: number;
}

export interface RecommendationsReport {
  runs: number;
  quote_requests: number;
  quote_request_rate: number | null;
  by_category: CategoryRuns[];
  leads_from_recommendations: number;
  won_from_recommendations: number;
}

export interface ForecastReport {
  available: boolean;
  months_with_orders: number;
  months_needed: number;
  message: string;
}

export interface ReportOverview {
  period: { start: string; end: string; months: number };
  generated_at: string;
  sales: SalesReport;
  leads: LeadsReport;
  service: ServiceReport;
  technicians: TechnicianRow[];
  recommendations: RecommendationsReport;
  forecast: ForecastReport;
}

export interface PeriodQuery {
  from?: string;
  to?: string;
}

export function overviewParams(query: PeriodQuery): URLSearchParams {
  const params = new URLSearchParams();
  if (query.from) params.set("from", query.from);
  if (query.to) params.set("to", query.to);
  return params;
}

export const reportsApi = {
  overview: (query: PeriodQuery = {}) => {
    const qs = overviewParams(query).toString();
    return apiRequest<ReportOverview>(`/api/v1/reports/overview${qs ? `?${qs}` : ""}`);
  },
};
