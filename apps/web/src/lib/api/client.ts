import { ApiError, networkProblem, toProblem } from "./errors";

const DEFAULT_TIMEOUT_MS = 10_000;

type SessionEndedListener = () => void;
const sessionEndedListeners = new Set<SessionEndedListener>();

/**
 * Be told when the server answers 401 to an app request (the session expired, was
 * revoked or the user was deactivated). The auth endpoints themselves are excluded:
 * their 401s are ordinary answers ("not signed in", "wrong password").
 */
export function onSessionEnded(listener: SessionEndedListener): () => void {
  sessionEndedListeners.add(listener);
  return () => {
    sessionEndedListeners.delete(listener);
  };
}

export interface ApiRequestOptions extends Omit<RequestInit, "body"> {
  /** JSON-serialisable request body. */
  json?: unknown;
  /** Non-2xx statuses whose body is a valid response (e.g. 503 from readiness). */
  allowStatuses?: number[];
  timeoutMs?: number;
}

/**
 * Base URL for API calls.
 * - Browser: same origin (`""`); Next.js rewrites /api/v1/* to the backend.
 * - Server (RSC, route handlers): call the backend directly via API_INTERNAL_URL.
 */
export function apiBaseUrl(): string {
  if (typeof window !== "undefined") {
    return "";
  }
  const internal = process.env.API_INTERNAL_URL;
  if (internal) {
    return internal.replace(/\/+$/, "");
  }
  if (process.env.NODE_ENV === "production") {
    throw new Error("API_INTERNAL_URL is not configured");
  }
  return "http://localhost:8000";
}

/**
 * Typed fetch wrapper for the backend. Throws `ApiError` for every failure
 * (HTTP error, network failure, timeout) — callers decide how to present it.
 * Contains no business logic.
 */
export async function apiRequest<T>(path: string, options: ApiRequestOptions = {}): Promise<T> {
  const {
    json,
    allowStatuses = [],
    timeoutMs = DEFAULT_TIMEOUT_MS,
    headers,
    signal,
    ...init
  } = options;

  const requestHeaders = new Headers(headers);
  requestHeaders.set("Accept", "application/json");
  requestHeaders.set("X-Requested-With", "fetch");
  if (json !== undefined) {
    requestHeaders.set("Content-Type", "application/json");
  }

  const timeoutSignal = AbortSignal.timeout(timeoutMs);
  const combinedSignal = signal ? AbortSignal.any([signal, timeoutSignal]) : timeoutSignal;

  let response: Response;
  try {
    response = await fetch(`${apiBaseUrl()}${path}`, {
      ...init,
      headers: requestHeaders,
      body: json === undefined ? undefined : JSON.stringify(json),
      signal: combinedSignal,
    });
  } catch (error) {
    const timedOut = timeoutSignal.aborted;
    throw new ApiError(
      networkProblem(
        timedOut ? "The server took too long to respond." : "Could not reach the server.",
      ),
      { cause: error },
    );
  }

  const requestId = response.headers.get("x-request-id");
  const body = await readBody(response);

  if (response.ok || allowStatuses.includes(response.status)) {
    return body as T;
  }
  if (response.status === 401 && !path.startsWith("/api/v1/auth/")) {
    for (const listener of sessionEndedListeners) listener();
  }
  throw new ApiError(toProblem(response.status, body, requestId));
}

async function readBody(response: Response): Promise<unknown> {
  if (response.status === 204) {
    return undefined;
  }
  const contentType = response.headers.get("content-type") ?? "";
  if (contentType.includes("json")) {
    try {
      return await response.json();
    } catch (error) {
      throw new ApiError(toProblem(response.status, null, response.headers.get("x-request-id")), {
        cause: error,
      });
    }
  }
  return await response.text();
}
