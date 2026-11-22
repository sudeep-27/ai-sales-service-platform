import { expect, test } from "@playwright/test";

import { api, signIn } from "./support";

test.describe("invalid input", () => {
  test("the sign-in form explains what is missing before calling the server", async ({ page }) => {
    await page.goto("/login");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByText("Enter your email address.")).toBeVisible();
    await expect(page.getByText("Enter your password.")).toBeVisible();
    await page.getByLabel("Email").fill("not-an-email");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByText("Enter a valid email address.")).toBeVisible();
    await expect(page.getByLabel("Email")).toHaveAttribute("aria-invalid", "true");
  });

  test("an empty lead form lists the fields to fix and creates nothing", async ({ page }) => {
    await signIn(page, "sales");
    await page.goto("/app/leads/new");
    await page.getByRole("button", { name: "Create lead" }).click();
    await expect(page.getByRole("alert").filter({ hasText: "Please fix" })).toBeVisible();
    await expect(
      page.getByText("Enter the customer's name (at least 2 characters)."),
    ).toBeVisible();
    await expect(page).toHaveURL(/\/app\/leads\/new$/);
  });

  test("a too-short ticket is explained field by field", async ({ page }) => {
    await signIn(page, "customer");
    await page.goto("/app/tickets/new");
    await page.getByLabel("Short title").fill("Hi");
    await page.getByLabel("What is happening?").fill("Broken");
    await page.getByRole("button", { name: "Send", exact: true }).click();
    await expect(page.getByText("Choose what kind of problem it is.")).toBeVisible();
    await expect(page.getByText("Give a short title (at least 5 characters).")).toBeVisible();
    await expect(page.getByText("Describe the problem (at least 10 characters).")).toBeVisible();
    await expect(page).toHaveURL(/\/app\/tickets\/new$/);
  });

  test("the server rejects invalid data even when the browser checks are skipped", async ({
    page,
  }) => {
    await signIn(page, "customer");
    const ticket = await api(page).post("/tickets", {
      category: "not_a_category",
      subject: "x",
      description: "y",
    });
    expect(ticket.status()).toBe(422);
    const fields = ((await ticket.json()) as { errors: { field: string }[] }).errors.map(
      (e) => e.field,
    );
    expect(fields.join(" ")).toMatch(/category/);
    // A customer cannot choose their own priority, even by calling the API directly.
    const sneaky = await api(page).post("/tickets", {
      category: "leak",
      subject: "Leak under the sink",
      description: "Water is leaking under the sink.",
      priority: "p1",
    });
    expect(sneaky.status()).toBe(422);
    expect(((await sneaky.json()) as { code: string }).code).toBe("FIELD_NOT_ALLOWED");

    await signIn(page, "admin");
    const period = await api(page).get("/reports/overview?from=2026-06-01&to=2026-01-01");
    expect(period.ok()).toBe(false);
    expect(((await period.json()) as { code: string }).code).toBe("INVALID_PERIOD");
  });
});
