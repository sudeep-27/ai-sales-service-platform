import { describe, expect, it } from "vitest";

import { ApiError } from "@/lib/api/errors";

import { loginErrorMessage, validateLogin } from "./login-validation";
import { loginUrl, safeNextPath } from "./redirect";
import { can, initials, toSessionUser } from "./roles";

describe("post-login redirect", () => {
  it("keeps in-app paths", () => {
    expect(safeNextPath("/app/products?q=panel")).toBe("/app/products?q=panel");
    expect(safeNextPath("/app")).toBe("/app");
  });

  it("refuses anything that could leave the app", () => {
    for (const next of [
      "https://evil.example",
      "//evil.example",
      "/\\evil.example",
      "/app//evil.example",
      "/apples",
      "javascript:alert(1)",
      "/login",
      "",
      null,
    ]) {
      expect(safeNextPath(next)).toBe("/app");
    }
  });

  it("builds the login link", () => {
    expect(loginUrl("/app")).toBe("/login");
    expect(loginUrl("/app/inventory?status=low")).toBe(
      "/login?next=%2Fapp%2Finventory%3Fstatus%3Dlow",
    );
  });
});

describe("login form", () => {
  it("validates before calling the API", () => {
    expect(validateLogin({ email: "", password: "" })).toEqual({
      email: "Enter your email address.",
      password: "Enter your password.",
    });
    expect(validateLogin({ email: "not-an-email", password: "x" })).toEqual({
      email: "Enter a valid email address.",
    });
    expect(validateLogin({ email: " a@b.co ", password: "x" })).toEqual({});
  });

  it("uses one message for bad credentials", () => {
    const problem = (status: number, code: string, detail: string | null = null) =>
      new ApiError({
        type: "about:blank",
        title: "t",
        status,
        code,
        detail,
        errors: [],
        request_id: null,
      });
    expect(loginErrorMessage(problem(401, "INVALID_CREDENTIALS"))).toBe(
      "Incorrect email or password.",
    );
    expect(loginErrorMessage(problem(429, "HTTP_429", "Try again in 15 minutes."))).toBe(
      "Try again in 15 minutes.",
    );
    expect(loginErrorMessage(problem(503, "SERVICE_UNAVAILABLE"))).toBe(
      "The server had a problem. Please try again in a moment.",
    );
  });
});

describe("permissions", () => {
  const user = toSessionUser({
    id: "u1",
    email: "tech@voltline.test",
    full_name: "Imran Pasha",
    role: "technician",
    permissions: ["inventory:read"],
    customer_id: null,
  });

  it("follows the server's permission list", () => {
    expect(can(user, "inventory:read")).toBe(true);
    expect(can(user, "inventory:manage")).toBe(false);
    expect(can(user, "catalog:manage")).toBe(false);
    expect(can(user, "dashboard:sales")).toBe(false);
  });

  it("derives initials", () => {
    expect(initials("Imran  Pasha")).toBe("IP");
    expect(initials("Priya")).toBe("P");
  });
});
