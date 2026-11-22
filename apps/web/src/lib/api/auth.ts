import { apiRequest } from "./client";
import type { MeResponse } from "./types";

export function fetchMe(signal?: AbortSignal): Promise<MeResponse> {
  return apiRequest<MeResponse>("/api/v1/auth/me", { signal });
}

export function login(email: string, password: string): Promise<MeResponse> {
  return apiRequest<MeResponse>("/api/v1/auth/login", {
    method: "POST",
    json: { email, password },
  });
}

export function logout(): Promise<void> {
  return apiRequest<void>("/api/v1/auth/logout", { method: "POST" });
}
