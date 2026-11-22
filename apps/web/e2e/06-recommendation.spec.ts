import { expect, test } from "@playwright/test";

import { api, dialog, mainNav, signIn } from "./support";

test.describe("recommendation flow", () => {
  test("a customer answers the solar questions, sees explained matches and requests a quote", async ({
    page,
  }) => {
    await signIn(page, "customer");
    await mainNav(page).getByRole("link", { name: "Recommendations", exact: true }).click();
    await page.getByRole("link", { name: /Rooftop solar/ }).click();
    await expect(page).toHaveURL(/\/app\/recommend\/solar/);

    // A wizard: answer the monthly use where it is asked, keep the other defaults.
    await page.getByLabel(/Monthly electricity use/).fill("350");
    for (let step = 0; step < 10; step++) {
      const next = page.getByRole("button", { name: "Next", exact: true });
      if (!(await next.isVisible())) break;
      await next.click();
    }
    await page.getByRole("button", { name: "Show recommendations" }).click();

    await expect(page).toHaveURL(/\/app\/recommend\/runs\/[0-9a-f-]{36}$/);
    await expect(
      page.getByRole("heading", { name: /Best matches|The product that fits/ }),
    ).toBeVisible();
    await expect(page.getByText("Best match").first()).toBeVisible();
    // Every score can be explained.
    await page.getByText("Why this score").first().click();
    await expect(page.getByRole("table", { name: /Score breakdown/ }).first()).toBeVisible();

    await page.getByRole("button", { name: "Request a quote" }).click();
    await dialog(page).getByLabel("Anything we should know?").fill("Please call after 6 pm.");
    await dialog(page).getByRole("button", { name: "Send request" }).click();
    await expect(page.getByText("Quote requested")).toBeVisible();

    // The request reaches the sales team as a lead from the recommendation.
    await signIn(page, "admin");
    const leads = (await (await api(page).get("/leads?q=Ravi&status=all&page_size=50")).json()) as {
      items: { customer_name: string; source: string }[];
    };
    expect(
      leads.items.some((l) => l.customer_name === "Ravi Gowda" && l.source === "recommendation"),
    ).toBe(true);
  });
});
