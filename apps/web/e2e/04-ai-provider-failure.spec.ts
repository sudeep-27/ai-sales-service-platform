import { expect, test } from "@playwright/test";

import { api, mainNav, signIn, unique } from "./support";

/**
 * The e2e API is configured with an AI provider that refuses every connection
 * (app.scripts.e2e_server). Each AI feature must fall back, and no workflow may stop.
 */
test.describe("when the AI provider is down", () => {
  test("the assistant says so and still answers from the catalogue and documents", async ({
    page,
  }) => {
    await signIn(page, "customer");
    await mainNav(page).getByRole("link", { name: "Assistant", exact: true }).click();
    await page.getByLabel("Your message").fill("What does the 3 kW on-grid solar kit include?");
    await page.getByRole("button", { name: "Send" }).click();
    await expect(page.getByText("The AI service is unavailable right now")).toBeVisible({
      timeout: 30_000,
    });
    await expect(page.getByRole("article", { name: "Search results" }).last()).toBeVisible();
  });

  test("a customer can still raise a service ticket (triage falls back to its rules)", async ({
    page,
  }) => {
    await signIn(page, "customer");
    await page.goto("/app/tickets/new");
    const subject = `Water purifier leaking ${unique()}`;
    await page.getByLabel("What kind of problem?").selectOption({ label: "Leak" });
    await page.getByLabel("Short title").fill(subject);
    await page
      .getByLabel("What is happening?")
      .fill("Water is dripping from the bottom of the purifier.");
    await page.getByRole("button", { name: "Send", exact: true }).click();
    await expect(page).toHaveURL(/\/app\/tickets\/[0-9a-f-]{36}$/);
    await expect(page.getByRole("heading", { name: subject })).toBeVisible();
  });

  test("sales can still create a lead (its score is rule-based)", async ({ page }) => {
    await signIn(page, "sales");
    const name = `Lakshmi Traders ${unique()}`;
    const tomorrow = new Date(Date.now() + 86_400_000).toISOString();
    const created = await api(page).post("/leads", {
      customer_name: name,
      phone: `98${String(Math.floor(Math.random() * 1e8)).padStart(8, "0")}`,
      city: "Mysuru",
      category_slug: "solar",
      source: "phone",
      next_follow_up_at: tomorrow,
    });
    expect(created.status(), await created.text()).toBe(201);
    const lead = (await created.json()) as { id: string };
    await page.goto(`/app/leads/${lead.id}`);
    await expect(page.getByRole("heading", { name, level: 1 })).toBeVisible();
  });
});
