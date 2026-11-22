import { expect, test } from "@playwright/test";

import { E2E_PASSWORD, api, mainNav, signIn, unique } from "./support";

test.describe("role permissions", () => {
  test("customers see only their own areas, and the server enforces it", async ({ page }) => {
    await signIn(page, "customer");
    const nav = mainNav(page);
    for (const visible of ["Dashboard", "Quotations", "Orders", "Service tickets"]) {
      await expect(nav.getByRole("link", { name: visible, exact: true })).toBeVisible();
    }
    for (const hidden of ["Leads", "Inventory", "Reports", "Jobs", "Knowledge base"]) {
      await expect(nav.getByRole("link", { name: hidden, exact: true })).toHaveCount(0);
    }
    // Typing the address does not help: the page explains, and the API refuses on its own.
    await page.goto("/app/leads");
    await expect(page.getByText("Not available for your role")).toBeVisible();
    expect((await api(page).get("/leads")).status()).toBe(403);
    expect((await api(page).get("/reports/overview")).status()).toBe(403);
    expect((await api(page).post("/inventory/adjustments", {})).status()).toBe(403);
  });

  test("technicians cannot open reports or change the catalogue", async ({ page }) => {
    await signIn(page, "tech");
    await expect(mainNav(page).getByRole("link", { name: "Jobs", exact: true })).toBeVisible();
    await page.goto("/app/reports");
    await expect(page.getByText("Not available for your role")).toBeVisible();
    expect((await api(page).get("/reports/overview")).status()).toBe(403);
    expect((await api(page).post("/catalog/products", {})).status()).toBe(403);
  });

  test("sales executives work leads but do not see admin pages", async ({ page }) => {
    await signIn(page, "sales");
    const nav = mainNav(page);
    await expect(nav.getByRole("link", { name: "Leads", exact: true })).toBeVisible();
    for (const hidden of ["Reports", "Categories", "Knowledge base"]) {
      await expect(nav.getByRole("link", { name: hidden, exact: true })).toHaveCount(0);
    }
    expect((await api(page).get("/reports/overview")).status()).toBe(403);
  });
});

test.describe("customer data isolation", () => {
  test("a customer cannot see another customer's ticket, in the app or through the API", async ({
    page,
    browser,
  }) => {
    // Ravi raises a ticket.
    await signIn(page, "customer");
    const subject = `Inverter display blank ${unique()}`;
    const created = await api(page).post("/tickets", {
      category: "not_working",
      subject,
      description: "The inverter display has been blank since this morning.",
    });
    expect(created.status(), await created.text()).toBe(201);
    const ravis = (await created.json()) as { id: string; ticket_number: string };

    // A second customer signs up and signs in in a separate browser context.
    const other = await browser.newContext();
    try {
      const otherPage = await other.newPage();
      await otherPage.goto("/login");
      const registered = await api(otherPage).post("/auth/register", {
        email: `meera.${unique()}@example.com`,
        full_name: "Meera Rao",
        password: E2E_PASSWORD,
      });
      expect(registered.status(), await registered.text()).toBe(201);

      await otherPage.goto(`/app/tickets/${ravis.id}`);
      await expect(otherPage.getByText("This ticket is not available")).toBeVisible();
      expect((await api(otherPage).get(`/tickets/${ravis.id}`)).status()).toBe(404);

      await otherPage.goto("/app/tickets");
      await expect(otherPage.getByRole("heading", { level: 1 })).toBeVisible();
      await expect(otherPage.getByText(subject)).toHaveCount(0);
      const list = (await (await api(otherPage).get("/tickets")).json()) as {
        items: { id: string }[];
      };
      expect(list.items.map((t) => t.id)).not.toContain(ravis.id);
    } finally {
      await other.close();
    }

    // Ravi still sees it.
    await page.goto(`/app/tickets/${ravis.id}`);
    await expect(page.getByRole("heading", { name: subject })).toBeVisible();
  });
});
