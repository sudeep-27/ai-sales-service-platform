import { apiRequest } from "./client";
import type { LivenessResponse, ReadinessResponse } from "./types";

export function getLiveness(init?: RequestInit): Promise<LivenessResponse> {
  return apiRequest<LivenessResponse>("/api/v1/health/live", { cache: "no-store", ...init });
}

/** Readiness returns 503 with a structured body when not ready; that is a valid result. */
export function getReadiness(init?: RequestInit): Promise<ReadinessResponse> {
  return apiRequest<ReadinessResponse>("/api/v1/health/ready", {
    cache: "no-store",
    allowStatuses: [503],
    ...init,
  });
}
