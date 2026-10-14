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
