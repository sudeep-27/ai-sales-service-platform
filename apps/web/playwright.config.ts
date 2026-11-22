import { defineConfig, devices } from "@playwright/test";

import { E2E_PASSWORD, WEB } from "./e2e/support";

/**
 * End-to-end tests of the critical workflows in a real browser (docs/TEST_PLAN.md).
 *
 * `pnpm e2e` starts its own servers and never touches development or demo data:
 * - API on :8001 via `app.scripts.e2e_server`: recreates the `voltline_e2e` database on
 *   the local PostgreSQL from TEST_DATABASE_URL, migrates and seeds it, ignores apps/api/.env
 *   and points the AI provider at an address that refuses connections (every AI feature
 *   runs its fallback).
 * - Web on :3001 (`next dev`) with its /api/v1 rewrite pointed at :8001.
 * Stop your own `pnpm dev` first: Next.js runs one dev server per project folder.
 */

export default defineConfig({
  testDir: "./e2e",
  // One shared database: run the specs one after another, in file order.
  fullyParallel: false,
  workers: 1,
  // A flaky step is a bug to fix, not something to retry away.
  retries: 0,
  forbidOnly: !!process.env.CI,
  timeout: 120_000,
  expect: { timeout: 15_000 },
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: WEB,
    navigationTimeout: 60_000,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    locale: "en-IN",
    timezoneId: "Asia/Kolkata",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: "uv run python -m app.scripts.e2e_server",
      cwd: "../api",
      url: "http://127.0.0.1:8001/api/v1/health/live",
      env: { E2E_PASSWORD },
      timeout: 300_000,
      reuseExistingServer: false,
      stdout: "pipe",
    },
    {
      command: "npx pnpm exec next dev --port 3001",
      url: `${WEB}/login`,
      env: { API_INTERNAL_URL: "http://127.0.0.1:8001" },
      timeout: 180_000,
      reuseExistingServer: false,
    },
  ],
});
