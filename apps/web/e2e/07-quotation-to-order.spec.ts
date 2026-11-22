import { expect, test, type Page } from "@playwright/test";

import { api, dialog, overview, paise, signIn } from "./support";

test.describe("quotation to order", () => {
  test("sales prepares and sends a quotation, the customer accepts it, payment is recorded and reports update", async ({
    page,
  }) => {
    await signIn(page, "admin");
    const before = await overview(page);
    const stockBefore = await stockOf(page, "SOL-KIT-3KW");

    // Sales prepares the quotation in the form; prices come from the server.
    await signIn(page, "sales");
    await page.goto("/app/quotations/new");
    await page.getByRole("searchbox", { name: "Customer" }).fill("Ravi");
    await page.getByRole("button", { name: /Ravi Gowda/ }).click();
    await page.getByRole("searchbox", { name: "Add a product" }).fill("SOL-KIT-3KW");
    await page.getByRole("button", { name: /3 kW on-grid solar kit/ }).click();
    await expect(page.getByLabel("Quantity for 3 kW on-grid solar kit")).toBeVisible();
    const totals = page.locator("section", { has: page.getByRole("heading", { name: "Totals" }) });
    await expect(totals.getByText("Total", { exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Save as draft" }).click();
    await expect(page).toHaveURL(/\/app\/quotations\/[0-9a-f-]{36}$/);
    const quotationId = page.url().split("/").pop() ?? "";

    const quotation = (await (await api(page).get(`/quotations/${quotationId}`)).json()) as {
      grand_total: string;
      status: string;
      customer: { id: string };
    };
    expect(quotation.status).toBe("draft");
    expect(paise(quotation.grand_total)).toBeGreaterThan(0n);

    await page.getByRole("button", { name: "Send to customer" }).click();
    await dialog(page).getByRole("button", { name: "Send", exact: true }).click();
    await expect(page.getByText("Quotation sent").first()).toBeVisible();

    // The browser cannot set a price: the API refuses unknown fields such as a unit price.
    const priced = await api(page).post("/quotations", {
      customer_id: quotation.customer.id,
      items: [{ product_id: stockBefore.product_id, quantity: "1", unit_price: "1.00" }],
    });
    expect(priced.status()).toBe(422);

    // The customer accepts; an order is created with the same server-calculated total.
    await signIn(page, "customer");
    await page.goto(`/app/quotations/${quotationId}`);
    await page.getByRole("button", { name: "Accept quotation" }).click();
    await dialog(page).getByRole("button", { name: "Accept", exact: true }).click();
    await expect(page).toHaveURL(/\/app\/orders\/[0-9a-f-]{36}$/);
    const orderId = page.url().split("/").pop() ?? "";
    const order = (await (await api(page).get(`/orders/${orderId}`)).json()) as {
      grand_total: string;
      balance_due: string;
      order_number: string;
    };
    expect(order.grand_total).toBe(quotation.grand_total);
    await expect(page.getByRole("heading", { level: 1 })).toContainText(order.order_number);

    // Accepting reserved the stock.
    await signIn(page, "admin");
    const stockAfter = await stockOf(page, "SOL-KIT-3KW");
    expect(stockAfter.reserved).toBe(stockBefore.reserved + 1);
    expect(stockAfter.available).toBe(stockBefore.available - 1);

    // The office records the full payment; nothing is "paid" until money is recorded.
    await page.goto(`/app/orders/${orderId}`);
    await page.getByRole("button", { name: "Record payment" }).click();
    const payment = dialog(page);
    await payment.getByRole("button", { name: /Use the full balance/ }).click();
    await payment.getByLabel("Method").selectOption({ label: "UPI" });
    await payment.getByLabel("Reference").fill("UPI-E2E-0001");
    await payment.getByRole("button", { name: "Record payment" }).click();
    await expect(page.getByText("Balance due", { exact: true }).locator("..")).toContainText(
      "₹0.00",
    );

    // The reports include the new order and payment.
    const after = await overview(page);
    expect(after.sales.orders).toBe(before.sales.orders + 1);
    expect(paise(after.sales.booked) - paise(before.sales.booked)).toBe(paise(order.grand_total));
    expect(paise(after.sales.collected) - paise(before.sales.collected)).toBe(
      paise(order.balance_due),
    );
    expect(after.quotations.accepted).toBe(before.quotations.accepted + 1);
    await page.goto("/app/reports");
    await expect(page.getByRole("heading", { name: "Sales", level: 2, exact: true })).toBeVisible();
  });
});

async function stockOf(page: Page, sku: string) {
  const response = await api(page).get(`/inventory/stock?q=${encodeURIComponent(sku)}`);
  expect(response.status(), await response.text()).toBe(200);
  const rows = (
    (await response.json()) as {
      items: {
        sku: string;
        product_id: string;
        reserved: number;
        available: number;
        on_hand: number;
      }[];
    }
  ).items;
  const row = rows.find((r) => r.sku === sku);
  if (!row) throw new Error(`No stock row for ${sku}`);
  return row;
}
