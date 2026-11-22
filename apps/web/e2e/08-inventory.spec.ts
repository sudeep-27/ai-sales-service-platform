import { expect, test } from "@playwright/test";

import { alertWith, api, dialog, mainNav, signIn, unique } from "./support";

interface StockRow {
  sku: string;
  on_hand: number;
  reserved: number;
  available: number;
}

test.describe("inventory changes", () => {
  test("an adjustment changes the stock, is recorded in the history, and cannot remove reserved units", async ({
    page,
  }) => {
    await signIn(page, "admin");
    const stock = async (): Promise<StockRow> => {
      const rows = (
        (await (await api(page).get("/inventory/stock?q=CCTV-KIT-4")).json()) as {
          items: StockRow[];
        }
      ).items;
      const row = rows.find((r) => r.sku === "CCTV-KIT-4");
      if (!row) throw new Error("No stock row for CCTV-KIT-4");
      return row;
    };
    const before = await stock();

    await mainNav(page).getByRole("link", { name: "Inventory", exact: true }).click();
    await page.getByRole("searchbox", { name: "Search stock" }).fill("CCTV-KIT-4");
    const row = page.getByRole("row").filter({ hasText: "4-camera HD CCTV kit" });
    await expect(row).toHaveCount(1);

    // Too many units out: the server refuses and nothing changes.
    await row.getByRole("button", { name: "Adjust" }).click();
    await dialog(page)
      .getByLabel("Change in units")
      .fill(String(-(before.on_hand + 5)));
    await dialog(page).getByLabel("Reason").fill("Stock count");
    await dialog(page).getByRole("button", { name: "Save adjustment" }).click();
    await expect(alertWith(page, "unreserved units can be removed")).toBeVisible();
    await dialog(page).getByRole("button", { name: "Cancel" }).click();
    expect((await stock()).on_hand).toBe(before.on_hand);

    // A valid adjustment: one unit damaged in transit.
    const reason = `Damaged in transit ${unique()}`;
    await row.getByRole("button", { name: "Adjust" }).click();
    await dialog(page).getByLabel("Change in units").fill("-1");
    await dialog(page).getByLabel("Reason").fill(reason);
    await dialog(page).getByRole("button", { name: "Save adjustment" }).click();
    await expect(dialog(page)).toHaveCount(0);
    const after = await stock();
    expect(after.on_hand).toBe(before.on_hand - 1);
    expect(after.available).toBe(before.available - 1);
    await expect(row).toContainText(String(after.available));

    await page.getByRole("tab", { name: "Movement history" }).click();
    await expect(page.getByRole("row").filter({ hasText: reason })).toBeVisible();
  });
});
