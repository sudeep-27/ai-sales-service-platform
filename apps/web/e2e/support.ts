import { expect, type APIResponse, type Page } from "@playwright/test";

/**
 * Password of the seeded accounts in the throwaway e2e database (recreated on every run,
 * reachable only on this computer). Not a credential for any real system.
 */
export const E2E_PASSWORD = process.env.E2E_PASSWORD ?? "voltline-e2e-throwaway-41";
export const WEB = "http://localhost:3001";

/** Seeded accounts (apps/api/app/scripts/seed.py). */
export const USERS = {
  admin: { email: "admin@voltline.test", name: "Priya Nair" },
  sales: { email: "sales@voltline.test", name: "Karthik Shenoy" },
  tech: { email: "tech@voltline.test", name: "Imran Pasha" },
  customer: { email: "customer@voltline.test", name: "Ravi Gowda" },
} as const;
export type Who = keyof typeof USERS;

/** Sign in through the real form (as `who`, whoever was signed in before) and wait for the dashboard. */
export async function signIn(page: Page, who: Who): Promise<void> {
  // Start signed out: the sign-in page sends an already signed-in user straight to the app.
  await page.context().clearCookies();
  await page.goto("/login");
  await page.getByLabel("Email").fill(USERS[who].email);
  await page.getByLabel("Password").fill(E2E_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/app$/);
  await expect(page.getByText(USERS[who].name).first()).toBeVisible();
}

/** Headers a browser page would send on a state-changing request (CSRF guard). */
const MUTATION_HEADERS = { "X-Requested-With": "fetch", Origin: WEB };

/** Call the API as the user signed in on `page` (same cookies), for setup or checks. */
export function api(page: Page) {
  const request = page.request;
  return {
    get: (path: string): Promise<APIResponse> => request.get(`/api/v1${path}`),
    post: (path: string, data?: unknown): Promise<APIResponse> =>
      request.post(`/api/v1${path}`, { data, headers: MUTATION_HEADERS }),
    patch: (path: string, data?: unknown): Promise<APIResponse> =>
      request.patch(`/api/v1${path}`, { data, headers: MUTATION_HEADERS }),
  };
}

/** A unique suffix so records created by different runs or tests never collide. */
export function unique(): string {
  return `${Date.now().toString(36)}${Math.floor(Math.random() * 1000)}`;
}

/** The nav link list of the sidebar (desktop layout). */
export function mainNav(page: Page) {
  return page.getByRole("navigation", { name: "Main" });
}

/**
 * An alert with this text. Next.js also renders an (empty) role="alert" route announcer,
 * so a bare getByRole("alert") matches two elements.
 */
export function alertWith(page: Page, text: string) {
  return page.getByRole("alert").filter({ hasText: text });
}

/** A money string from the API ("185000.00") in paise, for exact comparisons (never floats). */
export function paise(amount: string): bigint {
  const [rupees = "0", fraction = ""] = amount.split(".");
  return BigInt(rupees) * 100n + BigInt(fraction.padEnd(2, "0").slice(0, 2) || "0");
}

export interface Overview {
  sales: { orders: number; booked: string; collected: string; payments: number };
  quotations: { sent: number; accepted: number };
  feedback: { responses: number; rated_jobs: number };
  open_tickets: { open: number };
}

/** The admin report figures, read through the API as the signed-in admin on `page`. */
export async function overview(page: Page): Promise<Overview> {
  const response = await api(page).get("/reports/overview");
  expect(response.status(), await response.text()).toBe(200);
  return (await response.json()) as Overview;
}

/** The open dialog (native <dialog> opened as a modal). */
export function dialog(page: Page) {
  return page.getByRole("dialog");
}
