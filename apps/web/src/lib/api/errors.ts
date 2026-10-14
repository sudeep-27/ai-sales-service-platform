import type { FieldError, ProblemDetails } from "./types";

/** Error thrown by the API client for any non-success outcome. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly title: string;
  readonly detail: string | null;
  readonly fieldErrors: FieldError[];
  readonly requestId: string | null;

  constructor(problem: ProblemDetails, options?: { cause?: unknown }) {
    super(problem.detail ?? problem.title, options);
    this.name = "ApiError";
    this.status = problem.status;
    this.code = problem.code;
    this.title = problem.title;
    this.detail = problem.detail;
    this.fieldErrors = problem.errors;
    this.requestId = problem.request_id;
  }

  /** Field errors keyed by field path, for mapping onto form fields. */
  fieldErrorMap(): Record<string, string> {
    return Object.fromEntries(this.fieldErrors.map((e) => [e.field, e.message]));
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isFieldError(value: unknown): value is FieldError {
  return isRecord(value) && typeof value.field === "string" && typeof value.message === "string";
}

/**
 * Normalise any error response body into ProblemDetails. Bodies that are not
 * Problem Details (e.g. an HTML error page from a proxy) still produce a usable
 * error with an `HTTP_<status>` code instead of being swallowed.
 */
export function toProblem(status: number, body: unknown, requestId: string | null): ProblemDetails {
  if (isRecord(body) && typeof body.code === "string" && typeof body.title === "string") {
    return {
      type: typeof body.type === "string" ? body.type : "about:blank",
      title: body.title,
      status: typeof body.status === "number" ? body.status : status,
      code: body.code,
      detail: typeof body.detail === "string" ? body.detail : null,
      errors: Array.isArray(body.errors) ? body.errors.filter(isFieldError) : [],
      request_id: typeof body.request_id === "string" ? body.request_id : requestId,
    };
  }
  return {
    type: "about:blank",
    title: status >= 500 ? "Server error" : "Request failed",
    status,
    code: `HTTP_${status}`,
    detail: null,
    errors: [],
    request_id: requestId,
  };
}

export function networkProblem(detail: string): ProblemDetails {
  return {
    type: "about:blank",
    title: "Network error",
    status: 0,
    code: "NETWORK_ERROR",
    detail,
    errors: [],
    request_id: null,
  };
}
