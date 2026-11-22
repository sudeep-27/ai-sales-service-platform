import { describe, expect, it } from "vitest";

import { ApiError, toProblem } from "./errors";

describe("toProblem", () => {
  it("keeps a valid Problem Details body", () => {
    const problem = toProblem(
      409,
      {
        type: "about:blank",
        title: "Conflict",
        status: 409,
        code: "VERSION_CONFLICT",
        detail: "Stale version",
        errors: [{ field: "version", message: "stale", code: null }, { bogus: true }],
        request_id: "req-1",
      },
      "header-id",
    );

    expect(problem.code).toBe("VERSION_CONFLICT");
    expect(problem.errors).toEqual([{ field: "version", message: "stale", code: null }]);
    expect(problem.request_id).toBe("req-1");
  });

  it("produces a usable problem from a non-JSON body", () => {
    const problem = toProblem(502, "<html>Bad gateway</html>", "header-id");

    expect(problem).toMatchObject({ status: 502, code: "HTTP_502", request_id: "header-id" });
  });
});

describe("ApiError", () => {
  it("maps field errors by path", () => {
    const error = new ApiError(
      toProblem(
        422,
        {
          title: "Validation error",
          code: "VALIDATION_ERROR",
          errors: [
            { field: "items[0].quantity", message: "Must be positive", code: "greater_than" },
          ],
        },
        null,
      ),
    );

    expect(error.status).toBe(422);
    expect(error.fieldErrorMap()).toEqual({ "items[0].quantity": "Must be positive" });
  });
});
