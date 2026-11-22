import { expect, test } from "@playwright/test";

import { E2E_PASSWORD, USERS, alertWith, api, signIn } from "./support";

test.describe("authentication", () => {
  test("signs in with the right password and shows the user's dashboard", async ({ page }) => {
    await signIn(page, "admin");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  });

  test("rejects a wrong password without saying whether the account exists", async ({ page }) => {
    await page.goto("/login");
    await page.getByLabel("Email").fill(USERS.admin.email);
    await page.getByLabel("Password").fill(`${E2E_PASSWORD}-wrong`);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(alertWith(page, "Incorrect email or password.")).toBeVisible();
    await expect(page).toHaveURL(/\/login/);

    await page.getByLabel("Email").fill("nobody@voltline.test");
    await page.getByLabel("Password").fill(E2E_PASSWORD);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(alertWith(page, "Incorrect email or password.")).toBeVisible();
  });

  test("sends a signed-out visitor to sign-in and back to the page they wanted", async ({
    page,
  }) => {
    await page.goto("/app/orders");
    await expect(page).toHaveURL(/\/login\?next=%2Fapp%2Forders/);
    await page.getByLabel("Email").fill(USERS.sales.email);
    await page.getByLabel("Password").fill(E2E_PASSWORD);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/\/app\/orders$/);
  });

  test("signs out, and the session no longer works", async ({ page }) => {
    await signIn(page, "sales");
    await page.getByRole("button", { name: "Sign out" }).click();
    await expect(page).toHaveURL(/\/login\?signed_out=1/);
    await expect(page.getByText("You have been signed out.")).toBeVisible();
    expect((await api(page).get("/auth/me")).status()).toBe(401);
    await page.goto("/app/leads");
    await expect(page).toHaveURL(/\/login/);
  });

  test("a session ended elsewhere sends the user to sign-in with an explanation", async ({
    page,
  }) => {
    await signIn(page, "sales");
    // Let the dashboard finish loading first: a request still in flight when the session
    // ends would (correctly) redirect before the click below.
    await page.waitForLoadState("networkidle");
    // End the session behind the page's back, as an expiry or an admin would.
    expect((await api(page).post("/auth/logout")).status()).toBe(204);
    await page
      .getByRole("navigation", { name: "Main" })
      .getByRole("link", { name: "Leads" })
      .click();
    await expect(page).toHaveURL(/\/login\?.*expired=1/);
    await expect(page.getByText("Your session has ended.")).toBeVisible();
  });
});
