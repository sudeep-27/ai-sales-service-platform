import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { apiRequest, onSessionEnded } from "./client";
import { ApiError } from "./errors";

const fetchMock = vi.fn<typeof fetch>();

function jsonResponse(status: number, body: unknown, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", ...headers },
  });
}

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
  vi.stubEnv("API_INTERNAL_URL", "http://backend.test/");
});

afterEach(() => {
  fetchMock.mockReset();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("apiRequest", () => {
  it("calls the backend from the server with JSON headers", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(200, { status: "ok" }));

    const result = await apiRequest<{ status: string }>("/api/v1/health/live", {
      method: "POST",
      json: { a: 1 },
    });

    expect(result).toEqual({ status: "ok" });
    const [url, init] = fetchMock.mock.calls[0]!;
    expect(url).toBe("http://backend.test/api/v1/health/live");
    const headers = new Headers(init?.headers);
    expect(headers.get("content-type")).toBe("application/json");
    expect(headers.get("x-requested-with")).toBe("fetch");
    expect(init?.body).toBe('{"a":1}');
  });

  it("throws ApiError with the problem details on HTTP errors", async () => {
    fetchMock.mockResolvedValueOnce(
      jsonResponse(
        404,
        { title: "Not found", status: 404, code: "NOT_FOUND", detail: "Quotation not found" },
        { "x-request-id": "abc" },
      ),
    );

    const error = await apiRequest("/api/v1/x").catch((e: unknown) => e);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      status: 404,
      code: "NOT_FOUND",
      message: "Quotation not found",
      requestId: "abc",
    });
  });

  it("returns the body for explicitly allowed non-2xx statuses", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(503, { status: "not_ready" }));

    await expect(apiRequest("/api/v1/health/ready", { allowStatuses: [503] })).resolves.toEqual({
      status: "not_ready",
    });
  });

  it("wraps network failures in a NETWORK_ERROR ApiError", async () => {
    fetchMock.mockRejectedValueOnce(new TypeError("fetch failed"));

    await expect(apiRequest("/api/v1/x")).rejects.toMatchObject({
      status: 0,
      code: "NETWORK_ERROR",
    });
  });

  it("announces an ended session on a 401 from the app, not from the auth endpoints", async () => {
    const ended = vi.fn();
    const stop = onSessionEnded(ended);
    const unauthorized = () =>
      jsonResponse(401, { title: "Unauthorized", status: 401, code: "NOT_AUTHENTICATED" });

    fetchMock.mockResolvedValueOnce(unauthorized());
    await expect(apiRequest("/api/v1/auth/me")).rejects.toMatchObject({ status: 401 });
    expect(ended).not.toHaveBeenCalled();

    fetchMock.mockResolvedValueOnce(unauthorized());
    await expect(apiRequest("/api/v1/orders")).rejects.toMatchObject({ status: 401 });
    expect(ended).toHaveBeenCalledTimes(1);

    stop();
    fetchMock.mockResolvedValueOnce(unauthorized());
    await apiRequest("/api/v1/orders").catch(() => undefined);
    expect(ended).toHaveBeenCalledTimes(1);
  });
});
