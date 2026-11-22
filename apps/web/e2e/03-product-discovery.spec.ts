import { expect, test } from "@playwright/test";

import { mainNav, signIn } from "./support";

test.describe("product discovery", () => {
  test("staff find a product by search and category, and open its details", async ({ page }) => {
    await signIn(page, "sales");
    await mainNav(page).getByRole("link", { name: "Products", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Products", level: 1 })).toBeVisible();
    const table = page.getByRole("table");

    await page.getByRole("searchbox", { name: "Search products" }).fill("SOL-KIT-3KW");
    await expect(table.getByRole("link", { name: "3 kW on-grid solar kit" })).toBeVisible();
    await expect(table.getByRole("link", { name: "5 kW hybrid solar kit" })).toHaveCount(0);
    await expect(page).toHaveURL(/q=SOL-KIT-3KW/);

    await page.getByRole("button", { name: "Clear search" }).click();
    // the search box updates the address after a short pause; wait for it before filtering
    await expect(page).not.toHaveURL(/q=/);
    await page.getByLabel("Category", { exact: true }).selectOption({ label: "CCTV" });
    await expect(page).toHaveURL(/category_id=/);
    await expect(table.getByRole("link", { name: "4-camera HD CCTV kit" })).toBeVisible();
    await expect(table.getByRole("link", { name: "3 kW on-grid solar kit" })).toHaveCount(0);

    await table.getByRole("link", { name: "4-camera HD CCTV kit" }).click();
    await expect(
      page.getByRole("heading", { name: "4-camera HD CCTV kit", level: 1 }),
    ).toBeVisible();
    await expect(page.getByText(/SKU CCTV-KIT-4/).first()).toBeVisible();
  });

  test("an unknown product address shows a clear not-found page", async ({ page }) => {
    await signIn(page, "sales");
    await page.goto("/app/products/00000000-0000-0000-0000-000000000000");
    await expect(page.getByText("Product not found")).toBeVisible();
  });
});
